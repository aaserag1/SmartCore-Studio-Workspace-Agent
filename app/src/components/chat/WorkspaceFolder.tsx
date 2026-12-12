import { ChevronDown, FileCode2, Folder, FolderOpen, X } from "lucide-react";
import { api } from "../../api";
import type { WorkspaceFileReadResponse, WorkspaceTreeResponse } from "../../types";
import { IconButton } from "../ui";

interface WorkspaceFolderProps {
  t: Record<string, string>;
  activeWorkspace: WorkspaceTreeResponse | null;
  allowMutations: boolean;
  setAllowMutations: (enabled: boolean) => void;
  showExplorer: boolean;
  setShowExplorer: React.Dispatch<React.SetStateAction<boolean>>;
  handlePickFolder: () => Promise<void>;
  onClearWorkspace: () => void;
  onInsertFile: (path: string) => void;
  setPreviewFile: (file: WorkspaceFileReadResponse) => void;
  setError: (error: string) => void;
}

export function WorkspaceFolder({
  t, activeWorkspace, allowMutations, setAllowMutations, showExplorer, setShowExplorer,
  handlePickFolder, onClearWorkspace, onInsertFile, setPreviewFile, setError,
}: WorkspaceFolderProps) {
  return (
    <div className="border-t border-line p-3">
      {activeWorkspace ? (
        <div className="space-y-2">
          <div className="flex items-center gap-2">
            <FolderOpen className="h-4 w-4 shrink-0 text-accent" />
            <div className="min-w-0 flex-1">
              <div className="truncate text-[13px] font-medium text-fg">{activeWorkspace.name}</div>
              <div dir="ltr" className="truncate text-start font-mono text-[10px] text-fg-subtle">
                {activeWorkspace.root}
              </div>
            </div>
            <IconButton label={t.closeFolder} onClick={onClearWorkspace} className="h-6 w-6">
              <X className="h-3.5 w-3.5" />
            </IconButton>
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-[11px] text-fg-muted">
            <input
              type="checkbox"
              checked={allowMutations}
              onChange={(e) => setAllowMutations(e.target.checked)}
              className="accent-[var(--color-accent)]"
            />
            <span className="truncate">{allowMutations ? t.allowMutationsLabel : t.readOnlyFolderLabel}</span>
          </label>
          <div className="flex gap-1.5">
            <button
              type="button"
              onClick={() => setShowExplorer((v) => !v)}
              aria-expanded={showExplorer}
              className="inline-flex flex-1 items-center gap-1 rounded-md px-1.5 py-1 text-[11px] text-fg-muted hover:bg-surface hover:text-fg"
            >
              <ChevronDown className={`h-3 w-3 transition-transform ${showExplorer ? "" : "-rotate-90 rtl:rotate-90"}`} />
              {t.filesLabel}
              <span className="tabular text-fg-subtle">{activeWorkspace.entries.length}</span>
            </button>
            <button
              type="button"
              onClick={() => void handlePickFolder()}
              className="rounded-md px-1.5 py-1 text-[11px] text-fg-muted hover:bg-surface hover:text-fg"
            >
              {t.switchFolder}
            </button>
          </div>
          {showExplorer && (
            <div dir="ltr" className="max-h-56 overflow-y-auto rounded-md border border-line bg-surface py-1 font-mono text-[11px]">
              {activeWorkspace.entries.slice(0, 160).map((entry) => (
                <div
                  key={entry.path}
                  style={{ paddingLeft: `${entry.depth * 12 + 6}px` }}
                  className="group flex items-center gap-1 pe-1 text-fg-muted hover:bg-surface-2 hover:text-fg"
                >
                  <button
                    type="button"
                    onClick={() => {
                      if (entry.kind === "file") {
                        onInsertFile(entry.path);
                      }
                    }}
                    className="flex min-w-0 flex-1 items-center gap-1.5 py-0.5 text-left"
                    title={entry.kind === "file" ? `${t.insertFile}: @${entry.path}` : entry.path}
                  >
                    {entry.kind === "dir" ? (
                      <Folder className="h-3 w-3 shrink-0 text-fg-subtle" />
                    ) : (
                      <FileCode2 className="h-3 w-3 shrink-0 text-fg-subtle" />
                    )}
                    <span className="truncate">{entry.name}</span>
                  </button>
                  {entry.kind === "file" && (
                    <button
                      type="button"
                      onClick={() =>
                        void api
                          .readWorkspaceFile(activeWorkspace.root, entry.path)
                          .then(setPreviewFile)
                          .catch((err) => setError(String(err)))
                      }
                      className="shrink-0 rounded px-1 text-[10px] text-fg-subtle opacity-0 hover:text-fg group-hover:opacity-100"
                    >
                      {t.viewFile}
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        <button
          type="button"
          onClick={() => void handlePickFolder()}
          className="flex w-full items-start gap-2.5 rounded-md p-2 text-start hover:bg-surface"
        >
          <FolderOpen className="mt-0.5 h-4 w-4 shrink-0 text-fg-subtle" />
          <span className="min-w-0">
            <span className="block text-[13px] text-fg">{t.selectFolder}</span>
            <span className="mt-0.5 block text-[11px] leading-snug text-fg-subtle">{t.noFolderAttached}</span>
          </span>
        </button>
      )}
    </div>
  );
}
