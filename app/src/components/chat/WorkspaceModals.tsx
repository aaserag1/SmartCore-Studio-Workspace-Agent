import { useEffect, useState } from "react";
import { FileCode2, FolderOpen } from "lucide-react";
import type { WorkspaceFileReadResponse, WorkspaceRecentFolder, WorkspaceTreeResponse } from "../../types";
import { Modal } from "../Modal";
import { Button } from "../ui";

interface UseWorkspaceModalsOptions {
  t: Record<string, string>;
  activeWorkspace: WorkspaceTreeResponse | null;
  recentWorkspaces: WorkspaceRecentFolder[];
  workspacePickerRequest: number;
  onAttachWorkspace: (path: string) => Promise<void>;
  onAttached: () => void;
  setError: (error: string | null) => void;
}

export function useWorkspaceModals({
  t,
  activeWorkspace,
  recentWorkspaces,
  workspacePickerRequest,
  onAttachWorkspace,
  onAttached,
  setError,
}: UseWorkspaceModalsOptions) {
  const [showPathModal, setShowPathModal] = useState(false);
  const [manualPath, setManualPath] = useState("");
  const [previewFile, setPreviewFile] = useState<WorkspaceFileReadResponse | null>(null);

  useEffect(() => {
    if (!workspacePickerRequest) return;
    setManualPath(activeWorkspace?.root || recentWorkspaces[0]?.path || "");
    setShowPathModal(true);
  }, [workspacePickerRequest]);

  const handlePickFolder = async () => {
    setError(null);
    if (window.smartcoreDesktop?.selectFolder) {
      const picked = await window.smartcoreDesktop.selectFolder();
      if (picked) {
        try {
          await onAttachWorkspace(picked);
          onAttached();
        } catch (err) {
          setError(err instanceof Error ? err.message : t.couldNotOpenFolder);
        }
      }
      return;
    }
    setManualPath(activeWorkspace?.root || recentWorkspaces[0]?.path || "");
    setShowPathModal(true);
  };

  const handleAttachManual = async (pathToOpen: string) => {
    setError(null);
    try {
      await onAttachWorkspace(pathToOpen);
      setShowPathModal(false);
      onAttached();
    } catch (err) {
      setError(err instanceof Error ? err.message : t.invalidFolderPath);
    }
  };

  return {
    setPreviewFile,
    handlePickFolder,
    modalProps: {
      t,
      showPathModal,
      manualPath,
      setManualPath,
      recentWorkspaces,
      onClosePathModal: () => setShowPathModal(false),
      onAttachManual: handleAttachManual,
      previewFile,
      onClosePreview: () => setPreviewFile(null),
    },
  };
}

interface WorkspaceModalsProps {
  t: Record<string, string>;
  showPathModal: boolean;
  manualPath: string;
  setManualPath: (value: string) => void;
  recentWorkspaces: WorkspaceRecentFolder[];
  onClosePathModal: () => void;
  onAttachManual: (pathToOpen: string) => Promise<void>;
  previewFile: WorkspaceFileReadResponse | null;
  onClosePreview: () => void;
}

export function WorkspaceModals({
  t,
  showPathModal,
  manualPath,
  setManualPath,
  recentWorkspaces,
  onClosePathModal,
  onAttachManual,
  previewFile,
  onClosePreview,
}: WorkspaceModalsProps) {
  return (
    <>
      {/* Folder path dialog (browser fallback when there is no native picker) */}
      {showPathModal && (
        <Modal onClose={onClosePathModal} labelledBy="workspace-path-dialog-title" closeLabel={t.closeMenu} size="md">
          <h3 id="workspace-path-dialog-title" className="mb-4 text-sm font-semibold text-fg">
            {t.selectFolder}
          </h3>
          <div className="flex gap-2">
            <input
              dir="ltr"
              autoFocus
              value={manualPath}
              onChange={(e) => setManualPath(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void onAttachManual(manualPath)}
              placeholder={t.workspacePathPlaceholder}
              className="h-9 flex-1 rounded-lg border border-line-strong bg-canvas px-3 font-mono text-xs text-fg placeholder:text-fg-subtle focus:outline-none"
            />
            <Button variant="primary" onClick={() => void onAttachManual(manualPath)}>
              {t.open}
            </Button>
          </div>
          {recentWorkspaces.length > 0 && (
            <div className="mt-4 space-y-1">
              <div className="mb-1.5 text-[11px] text-fg-subtle">{t.recentFolders}</div>
              {recentWorkspaces.map((w) => (
                <button
                  key={w.path}
                  type="button"
                  onClick={() => void onAttachManual(w.path)}
                  className="flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-start hover:bg-surface-2"
                >
                  <FolderOpen className="h-3.5 w-3.5 shrink-0 text-fg-subtle" />
                  <span className="truncate text-[13px] text-fg">{w.name}</span>
                  <span dir="ltr" className="ms-auto truncate font-mono text-[10px] text-fg-subtle">
                    {w.path}
                  </span>
                </button>
              ))}
            </div>
          )}
        </Modal>
      )}

      {previewFile && (
        <Modal onClose={onClosePreview} label={previewFile.path} closeLabel={t.closeMenu} wide>
          <div className="mb-3 flex items-center gap-2">
            <FileCode2 className="h-4 w-4 text-fg-subtle" />
            <code dir="ltr" className="truncate text-xs font-medium text-fg">
              {previewFile.path}
            </code>
            <span className="tabular text-[11px] text-fg-subtle">{previewFile.total_lines} lines</span>
          </div>
          <pre dir="ltr" className="max-h-[65vh] overflow-auto rounded-lg border border-line bg-canvas p-3 font-mono text-xs leading-relaxed text-fg-muted">
            {previewFile.content}
          </pre>
        </Modal>
      )}
    </>
  );
}
