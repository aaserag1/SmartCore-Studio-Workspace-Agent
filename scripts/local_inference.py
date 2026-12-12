"""One bundled llama.cpp process and the model Studio owns."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time

LOCAL_MODEL = "studio/local/qwen3-1.7b"
MODEL_NAME = "qwen3-1.7b"
MODEL_URL = (
    "https://huggingface.co/ggml-org/Qwen3-1.7B-GGUF/resolve/"
    "daeb8e2d528a760970442092f6bf1e55c3b659eb/Qwen3-1.7B-Q4_K_M.gguf"
)
DOWNLOAD_SIZE = 1_282_439_264
DOWNLOAD_SHA = "d2387ca2dbfee2ffabce7120d3770dadca0b293052bc2f0e138fdc940d9bc7b5"
OLLAMA_SIZE = 1_359_279_776
OLLAMA_SHA = "3d0b790534fe4b79525fc3692950408dca41171676ed7e21db57af5c65ef6ab6"


class LocalInference:
    def __init__(self, data_root: Path, runtime_dir: Path | None = None) -> None:
        executable = "llama-server.exe" if os.name == "nt" else "llama-server"
        if runtime_dir is None:
            runtime_dir = (
                Path(sys.executable).parent / "local-inference" if getattr(sys, "frozen", False)
                else Path(__file__).resolve().parent.parent / "build" / "local-inference"
            )
        self.binary = runtime_dir / executable
        self.weights = data_root / ".smartcore" / "models" / f"{MODEL_NAME}.gguf"
        try:
            self.import_source = Path.home() / ".ollama" / "models" / "blobs" / f"sha256-{OLLAMA_SHA}"
        except RuntimeError:
            self.import_source = None
        self._install_lock = threading.Lock()
        self._process_lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._cancel = threading.Event()
        self._error = ""
        self._transferred = 0
        self._expected = DOWNLOAD_SIZE
        self._process: subprocess.Popen | None = None
        self._endpoint: tuple[str, str] | None = None
        self._validated: tuple[int, int, int] | None = None
        self._invalid_weights = False
        self._invalid_import = False

    @staticmethod
    def _has_size(path: Path, sizes: tuple[int, ...]) -> bool:
        try:
            return not path.is_symlink() and path.is_file() and path.stat().st_size in sizes
        except OSError:
            return False

    def ready(self) -> bool:
        return not self._invalid_weights and self.binary.is_file() and self._has_size(self.weights, (DOWNLOAD_SIZE, OLLAMA_SIZE))

    def _can_import(self) -> bool:
        return self.import_source is not None and not self._invalid_import and self._has_size(self.import_source, (OLLAMA_SIZE,))

    def status(self) -> dict:
        ready = self.ready()
        reusable = self._can_import()
        return {
            "available": self.binary.is_file(),
            "ready": ready,
            "running": self._process is not None and self._process.poll() is None,
            "working": self._worker is not None and self._worker.is_alive(),
            "can_import": reusable,
            "bytes": self._transferred,
            "size": self.weights.stat().st_size if ready else self._expected if self._worker and self._worker.is_alive()
            else OLLAMA_SIZE if reusable else DOWNLOAD_SIZE,
            "error": self._error,
        }

    def install(self) -> None:
        with self._install_lock:
            if not self.binary.is_file():
                raise ValueError("runtime_missing")
            if self.ready() or (self._worker and self._worker.is_alive()):
                return
            self._cancel.clear()
            self._error = ""
            self._transferred = 0
            self._worker = threading.Thread(target=self._install, name="smartcore-local-model", daemon=True)
            self._worker.start()

    def _install(self) -> None:
        temporary = self.weights.with_suffix(".part")
        reuse = self._can_import()
        self._expected = OLLAMA_SIZE if reuse else DOWNLOAD_SIZE
        expected_sha = OLLAMA_SHA if reuse else DOWNLOAD_SHA
        transfer_errors: tuple[type[Exception], ...] = (OSError, ValueError)
        if not reuse:
            import httpx
            transfer_errors = (httpx.HTTPError, OSError, ValueError)
        try:
            self.weights.parent.mkdir(exist_ok=True, parents=True)
            if shutil.disk_usage(self.weights.parent).free < self._expected:
                self._error = "disk_space"
                return
            temporary.unlink(missing_ok=True)
            with temporary.open("xb") as output:
                if reuse and self.import_source is not None:
                    with self.import_source.open("rb") as source:
                        self._copy(iter(lambda: source.read(1024 * 1024), b""), output, expected_sha)
                else:
                    with httpx.stream("GET", MODEL_URL, follow_redirects=True, trust_env=False,
                                      timeout=httpx.Timeout(20, connect=8)) as response:
                        response.raise_for_status()
                        self._copy(response.iter_bytes(chunk_size=1024 * 1024), output, expected_sha)
            temporary.replace(self.weights)
            self._invalid_weights = False
        except transfer_errors as exc:
            if not self._cancel.is_set():
                self._error = "integrity" if isinstance(exc, ValueError) else "transfer"
                if reuse and isinstance(exc, ValueError):
                    self._invalid_import = True
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def _copy(self, chunks, output, expected_sha: str) -> None:
        digest = hashlib.sha256()
        for chunk in chunks:
            if self._cancel.is_set():
                raise OSError("Transfer stopped")
            if self._transferred + len(chunk) > self._expected:
                raise ValueError("Unexpected model size")
            output.write(chunk)
            digest.update(chunk)
            self._transferred += len(chunk)
        if self._transferred != self._expected or digest.hexdigest() != expected_sha:
            raise ValueError("Model verification failed")

    def _verify_weights(self) -> None:
        stat = self.weights.stat()
        version = (stat.st_size, stat.st_mtime_ns, stat.st_ino)
        if version == self._validated:
            return
        expected = {DOWNLOAD_SIZE: DOWNLOAD_SHA, OLLAMA_SIZE: OLLAMA_SHA}.get(stat.st_size)
        with self.weights.open("rb") as model:
            if not expected or hashlib.file_digest(model, "sha256").hexdigest() != expected:
                self._invalid_weights = True
                self._error = "integrity"
                raise RuntimeError("Local model failed SHA-256 verification.")
        self._validated = version

    def endpoint(self) -> tuple[str, str]:
        import httpx

        with self._process_lock:
            if self._process and self._process.poll() is None and self._endpoint:
                return self._endpoint
            if not self.ready():
                raise RuntimeError("Install the local model in Studio first.")
            self._verify_weights()
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = listener.getsockname()[1]
            token = secrets.token_urlsafe(32)
            # Only pass system variables needed by the executable and its libraries.
            env = {name: value for name, value in os.environ.items()
                   if name.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP"}}
            env["LLAMA_API_KEY"] = token
            self._process = subprocess.Popen(
                [str(self.binary), "-m", str(self.weights), "--alias", MODEL_NAME,
                 "--host", "127.0.0.1", "--port", str(port), "--ctx-size", "4096",
                 "--parallel", "1", "--n-gpu-layers", "0", "--no-webui",
                 "--sleep-idle-seconds", "180"],
                cwd=self.binary.parent, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            url = f"http://127.0.0.1:{port}"
            headers = {"Authorization": f"Bearer {token}"}
            with httpx.Client(timeout=1, trust_env=False, follow_redirects=False) as client:
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline and self._process.poll() is None:
                    try:
                        # Authenticated discovery also rejects unrelated listeners.
                        if client.get(f"{url}/v1/models").status_code == 401:
                            response = client.get(f"{url}/v1/models", headers=headers)
                            entries = response.json().get("data", []) if response.status_code == 200 else []
                            if any(row.get("id") == MODEL_NAME for row in entries):
                                self._endpoint = (url, token)
                                return self._endpoint
                    except (httpx.HTTPError, ValueError):
                        pass
                    time.sleep(0.3)
            self._stop_process()
            raise RuntimeError("Studio could not start the bundled local model.")

    def _stop_process(self) -> None:
        process, self._process = self._process, None
        self._endpoint = None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)

    def close(self) -> None:
        with self._install_lock:
            self._cancel.set()
            worker = self._worker
        if worker and worker.is_alive():
            worker.join(timeout=22)
        with self._process_lock:
            self._stop_process()
