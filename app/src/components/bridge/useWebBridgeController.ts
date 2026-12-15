import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../api";
import type { BridgeAdapter, BridgeStatusResponse } from "../../types";

interface UseWebBridgeControllerParams {
  t: Record<string, string>;
  onRefreshAll: () => void;
  onStatusChange?: (status: BridgeStatusResponse) => void;
}

export function useWebBridgeController({
  t,
  onRefreshAll,
  onStatusChange,
}: UseWebBridgeControllerParams) {
  const [status, setStatus] = useState<BridgeStatusResponse | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [customUrl, setCustomUrl] = useState("");
  const [selectedPwSite, setSelectedPwSite] = useState("deepseek");
  const [testModel, setTestModel] = useState("bridge/auto");
  const [testPrompt, setTestPrompt] = useState(
    "Reply with one short sentence confirming the bridge works.",
  );
  const [testReply, setTestReply] = useState<string | null>(null);
  const [webhookUrl, setWebhookUrl] = useState("");
  const [webhookSecret, setWebhookSecret] = useState("");
  const [rateLimitMs, setRateLimitMs] = useState(1500);
  const [sendHistory, setSendHistory] = useState(true);
  const [selectedAdapterId, setSelectedAdapterId] = useState("custom");
  const [adapterForm, setAdapterForm] = useState<BridgeAdapter | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const loadSeqRef = useRef(0);
  const onStatusChangeRef = useRef(onStatusChange);
  onStatusChangeRef.current = onStatusChange;
  const selectedAdapterIdRef = useRef(selectedAdapterId);
  selectedAdapterIdRef.current = selectedAdapterId;
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const savedTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      if (savedTimerRef.current) clearTimeout(savedTimerRef.current);
    };
  }, []);

  const flashSaved = useCallback(() => {
    if (!mountedRef.current) return;
    setSavedNotice(t.saved);
    if (savedTimerRef.current) clearTimeout(savedTimerRef.current);
    savedTimerRef.current = setTimeout(() => {
      if (mountedRef.current) setSavedNotice(null);
    }, 1500);
  }, [t.saved]);

  const loadBridge = useCallback(async (syncForms = false) => {
    const seq = ++loadSeqRef.current;
    try {
      const data = await api.getBridgeStatus();
      if (!mountedRef.current || seq !== loadSeqRef.current) return;
      setStatus(data);
      onStatusChangeRef.current?.(data);
      if (syncForms) {
        setWebhookUrl(data.webhook_url || "");
        setRateLimitMs(data.rate_limit_ms || 1500);
        setSendHistory(Boolean(data.send_history));
        const chosen =
          data.adapters.find((a) => a.id === selectedAdapterIdRef.current) ||
          data.adapters[0] ||
          null;
        setAdapterForm(chosen);
      }
      setError(null);
    } catch (err) {
      if (!mountedRef.current || seq !== loadSeqRef.current) return;
      setError(err instanceof Error ? err.message : "Failed to load bridge status");
    }
  }, []);

  useEffect(() => {
    void loadBridge(true);
    const timer = setInterval(() => void loadBridge(false), 3000);
    return () => clearInterval(timer);
  }, [loadBridge]);

  const copyText = useCallback(async (id: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      if (!mountedRef.current) return;
      setCopiedId(id);
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      copyTimerRef.current = setTimeout(() => {
        if (mountedRef.current) setCopiedId(null);
      }, 1500);
    } catch {
      // Ignore clipboard write rejection outside secure contexts.
    }
  }, []);

  const handleRotateToken = useCallback(async () => {
    try {
      await api.rotateBridgeToken();
      await loadBridge(false);
    } catch (err) {
      if (mountedRef.current) {
        setError(err instanceof Error ? err.message : "Could not rotate bridge token");
      }
    }
  }, [loadBridge]);

  const handleOpenPlaywright = useCallback(
    async (adapterId: string, urlOverride?: string) => {
      setBusy(true);
      setError(null);
      try {
        await api.openPlaywrightBridge(adapterId, urlOverride);
        await loadBridge(false);
        onRefreshAll();
      } catch (err) {
        if (mountedRef.current) {
          setError(err instanceof Error ? err.message : "Could not open persistent browser.");
        }
      } finally {
        if (mountedRef.current) setBusy(false);
      }
    },
    [loadBridge, onRefreshAll],
  );

  const handleClosePlaywright = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      await api.closePlaywrightBridge();
      await loadBridge(false);
      onRefreshAll();
    } catch (err) {
      if (mountedRef.current) {
        setError(err instanceof Error ? err.message : "Could not close persistent browser.");
      }
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }, [loadBridge, onRefreshAll]);

  const handleToggleTab = useCallback(
    async (targetId: string, enabled: boolean) => {
      try {
        await api.toggleBridgeTab(targetId, enabled);
        await loadBridge(false);
      } catch (err) {
        if (mountedRef.current) {
          setError(err instanceof Error ? err.message : "Could not update bridge tab");
        }
      }
    },
    [loadBridge],
  );

  const handleRunTest = useCallback(async () => {
    if (!testPrompt.trim()) return;
    setBusy(true);
    setError(null);
    setTestReply(null);
    try {
      const res = await api.testBridgePrompt(testModel, testPrompt);
      if (!mountedRef.current) return;
      setTestReply(String(res.content || JSON.stringify(res)));
      await loadBridge(false);
    } catch (err) {
      if (mountedRef.current) {
        setError(err instanceof Error ? err.message : "Bridge test failed");
      }
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }, [loadBridge, testModel, testPrompt]);

  const handleSaveSettings = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const next = await api.updateBridgeSettings({
        webhook_url: webhookUrl.trim(),
        webhook_secret: webhookSecret ? webhookSecret : undefined,
        rate_limit_ms: rateLimitMs,
        send_history: sendHistory,
      });
      if (!mountedRef.current) return;
      loadSeqRef.current += 1;
      setStatus(next);
      onStatusChangeRef.current?.(next);
      setWebhookSecret("");
      flashSaved();
    } catch (err) {
      if (mountedRef.current) {
        setError(err instanceof Error ? err.message : "Could not save bridge settings");
      }
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }, [flashSaved, rateLimitMs, sendHistory, webhookSecret, webhookUrl]);

  const handleSaveAdapter = useCallback(async () => {
    if (!adapterForm) return;
    setBusy(true);
    setError(null);
    try {
      await api.saveBridgeAdapter(adapterForm);
      await loadBridge(false);
      flashSaved();
    } catch (err) {
      if (mountedRef.current) {
        setError(err instanceof Error ? err.message : "Could not save adapter");
      }
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }, [adapterForm, flashSaved, loadBridge]);

  const handleSelectAdapter = useCallback(
    (nextId: string) => {
      setSelectedAdapterId(nextId);
      const found = status?.adapters.find((a) => a.id === nextId) || null;
      setAdapterForm(found ? { ...found } : null);
    },
    [status],
  );

  return {
    status,
    copiedId,
    customUrl,
    setCustomUrl,
    selectedPwSite,
    setSelectedPwSite,
    testModel,
    setTestModel,
    testPrompt,
    setTestPrompt,
    testReply,
    webhookUrl,
    setWebhookUrl,
    webhookSecret,
    setWebhookSecret,
    rateLimitMs,
    setRateLimitMs,
    sendHistory,
    setSendHistory,
    selectedAdapterId,
    adapterForm,
    setAdapterForm,
    busy,
    error,
    savedNotice,
    copyText,
    handleRotateToken,
    handleOpenPlaywright,
    handleClosePlaywright,
    handleToggleTab,
    handleRunTest,
    handleSaveSettings,
    handleSaveAdapter,
    handleSelectAdapter,
  };
}
