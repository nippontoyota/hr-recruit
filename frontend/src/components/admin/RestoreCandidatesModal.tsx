import React, { useState } from 'react';
import { toast } from 'sonner';
import {
  AlertTriangle,
  CheckCircle2,
  FileSpreadsheet,
  FileText,
  Image as ImageIcon,
  Loader2,
  RotateCcw,
  ShieldCheck,
  Upload,
} from 'lucide-react';
import { Modal } from '../ui';
import {
  commitRestoreCandidate,
  previewRestoreCandidates,
  type RestoreAvailableUser,
  type RestoreCandidatePreviewItem,
} from '../../api/admin';

const UNLINK_USER_SENTINEL = '__UNLINK__';

interface RestoreCandidatesModalProps {
  isOpen: boolean;
  onClose: () => void;
  onRestored?: () => void;
}

const TABLE_KEYS = [
  { key: 'candidates', label: 'candidates', required: true },
  { key: 'stage_history', label: 'stage_history', required: false },
  { key: 'evaluations', label: 'evaluations', required: false },
  { key: 'documents', label: 'documents', required: false },
  { key: 'communications', label: 'communications', required: false },
  { key: 'activity_logs', label: 'activity_logs', required: false },
  { key: 'candidate_profiles', label: 'candidate_profiles', required: false },
] as const;

type RowStatus = {
  state: 'idle' | 'restoring' | 'restored' | 'error';
  message?: string;
};

export default function RestoreCandidatesModal({
  isOpen,
  onClose,
  onRestored,
}: RestoreCandidatesModalProps) {
  const [inputMode, setInputMode] = useState<'combined' | 'separate'>('combined');
  const [rawCsvText, setRawCsvText] = useState('');
  const [tableTexts, setTableTexts] = useState<Record<string, string>>({});
  const [parsing, setParsing] = useState(false);
  const [parseError, setParseError] = useState<string | null>(null);
  const [detectedTables, setDetectedTables] = useState<string[]>([]);
  const [candidates, setCandidates] = useState<RestoreCandidatePreviewItem[]>([]);
  const [availableUsers, setAvailableUsers] = useState<RestoreAvailableUser[]>([]);
  const [userResolutions, setUserResolutions] = useState<Record<string, string>>({});
  const [photos, setPhotos] = useState<Record<string, File | null>>({});
  const [resumes, setResumes] = useState<Record<string, File | null>>({});
  const [statuses, setStatuses] = useState<Record<string, RowStatus>>({});
  const [restoringAll, setRestoringAll] = useState(false);

  const resetPreview = () => {
    setCandidates([]);
    setDetectedTables([]);
    setAvailableUsers([]);
    setUserResolutions({});
    setParseError(null);
    setStatuses({});
  };

  const handleLoadCombinedFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setRawCsvText(text);
    resetPreview();
  };

  const handleLoadSeparateFile = async (
    key: string,
    e: React.ChangeEvent<HTMLInputElement>
  ) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setTableTexts((prev) => ({ ...prev, [key]: text }));
    resetPreview();
  };

  const handlePreview = async () => {
    try {
      setParsing(true);
      setParseError(null);
      const result =
        inputMode === 'combined'
          ? await previewRestoreCandidates({ raw_csv_text: rawCsvText })
          : await previewRestoreCandidates({ tables: tableTexts });

      setDetectedTables(result.detected_tables || []);
      setCandidates(result.candidates || []);
      setAvailableUsers(result.available_users || []);
      setUserResolutions({});
      const initialStatuses: Record<string, RowStatus> = {};
      for (const c of result.candidates || []) {
        initialStatuses[c.id] = { state: 'idle' };
      }
      setStatuses(initialStatuses);
      if (!result.candidates?.length) {
        setParseError('No candidates found in CSV input.');
      }
    } catch (err: any) {
      const msg =
        err?.response?.data?.detail || err?.message || 'Failed to parse CSV input.';
      setParseError(msg);
      toast.error(msg);
    } finally {
      setParsing(false);
    }
  };

  const restoreOne = async (item: RestoreCandidatePreviewItem): Promise<boolean> => {
    setStatuses((prev) => ({ ...prev, [item.id]: { state: 'restoring' } }));
    try {
      const userIdMap: Record<string, string | null> = {};
      for (const uid of item.missing_user_ids) {
        const chosen = userResolutions[uid];
        if (chosen) {
          userIdMap[uid] = chosen === UNLINK_USER_SENTINEL ? null : chosen;
        }
      }
      const res = await commitRestoreCandidate(
        item.bundle,
        photos[item.id] || null,
        resumes[item.id] || null,
        userIdMap
      );
      setStatuses((prev) => ({
        ...prev,
        [item.id]: {
          state: 'restored',
          message: `Restored (${res.uploaded_files} file${res.uploaded_files === 1 ? '' : 's'} uploaded)`,
        },
      }));
      toast.success(`Restored ${item.candidate_id} (${item.full_name})`);
      onRestored?.();
      return true;
    } catch (err: any) {
      const msg =
        err?.response?.data?.detail || err?.message || 'Restore failed.';
      setStatuses((prev) => ({
        ...prev,
        [item.id]: { state: 'error', message: msg },
      }));
      toast.error(`${item.candidate_id}: ${msg}`);
      return false;
    }
  };

  const hasUnresolvedMissingUsers = (item: RestoreCandidatePreviewItem) =>
    item.missing_user_ids.some((uid) => !userResolutions[uid]);

  const canRestoreItem = (item: RestoreCandidatePreviewItem) => {
    const st = statuses[item.id]?.state;
    return (
      !item.already_exists &&
      !hasUnresolvedMissingUsers(item) &&
      st !== 'restoring' &&
      st !== 'restored'
    );
  };

  const readyItems = candidates.filter(canRestoreItem);

  const handleRestoreAll = async () => {
    if (!readyItems.length) return;
    setRestoringAll(true);
    try {
      for (const item of readyItems) {
        await restoreOne(item);
      }
    } finally {
      setRestoringAll(false);
    }
  };

  const hasInput =
    inputMode === 'combined'
      ? rawCsvText.trim().length > 0
      : Object.values(tableTexts).some((v) => v.trim().length > 0);

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      size="lg"
      title="Candidate Data Recovery"
      description="Admin recovery console — validate exported CSV records, attach original media, and restore missing candidate records atomically."
      bodyClassName="bg-slate-50/70"
    >
      <div className="p-6 space-y-5">
        {/* Safeguard Notice */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-600 shadow-2xs">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-600" />
            <span>
              <strong className="font-semibold text-slate-800">Non-destructive import:</strong>{' '}
              Existing candidate IDs are never overwritten; database &amp; storage rollback automatically on error.
            </span>
          </div>
          <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-slate-600">
            Admin Only
          </span>
        </div>

        {/* Mode Switcher & Primary Controls */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-100/80 p-1 text-xs font-medium">
            <button
              type="button"
              onClick={() => {
                setInputMode('combined');
                resetPreview();
              }}
              className={`rounded-md px-3.5 py-1.5 font-medium transition-all cursor-pointer ${
                inputMode === 'combined'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Combined CSV Export
            </button>
            <button
              type="button"
              onClick={() => {
                setInputMode('separate');
                resetPreview();
              }}
              className={`rounded-md px-3.5 py-1.5 font-medium transition-all cursor-pointer ${
                inputMode === 'separate'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Separate Tables (7 CSVs)
            </button>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setRawCsvText('');
                setTableTexts({});
                setPhotos({});
                setResumes({});
                resetPreview();
              }}
              disabled={!hasInput && candidates.length === 0}
              className="inline-flex h-9 items-center rounded-md border border-slate-200 bg-white px-3.5 text-xs font-semibold text-slate-700 shadow-2xs transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
            >
              Clear
            </button>
            <button
              type="button"
              disabled={parsing || !hasInput}
              onClick={handlePreview}
              className="inline-flex h-9 items-center gap-2 rounded-md bg-slate-900 px-4 text-xs font-semibold text-white shadow-2xs transition-colors hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
            >
              {parsing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileSpreadsheet className="h-3.5 w-3.5" />}
              {parsing ? 'Parsing…' : 'Parse & Preview'}
            </button>
          </div>
        </div>

        {/* Input Panel */}
        {inputMode === 'combined' ? (
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-slate-800">
                  Combined Supabase CSV Export
                </span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-medium text-slate-500">
                  .csv / .txt
                </span>
              </div>
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-100">
                <Upload className="h-3.5 w-3.5 text-slate-500" />
                Load file
                <input
                  type="file"
                  accept=".csv,.txt,text/csv,text/plain"
                  className="hidden"
                  onChange={handleLoadCombinedFile}
                />
              </label>
            </div>
            <textarea
              value={rawCsvText}
              onChange={(e) => {
                setRawCsvText(e.target.value);
                if (candidates.length) resetPreview();
              }}
              rows={8}
              placeholder="Paste raw CSV payload containing candidates, stage_history, evaluations, documents, communications, activity_logs, candidate_profiles..."
              className="w-full rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 font-mono text-xs leading-relaxed text-slate-800 placeholder:text-slate-400 transition-colors focus:border-slate-400 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/10"
            />
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span>Multi-table exports separated by headers are automatically split and validated.</span>
              {rawCsvText.trim() && (
                <span className="font-mono tabular-nums text-slate-500">
                  {rawCsvText.trim().split('\n').length} lines
                </span>
              )}
            </div>
          </div>
        ) : (
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {TABLE_KEYS.map(({ key, label, required }) => {
                const loaded = Boolean(tableTexts[key]?.trim());
                const rowCount = loaded ? Math.max(0, tableTexts[key].trim().split('\n').length - 1) : 0;
                return (
                  <div
                    key={key}
                    className={`flex items-center justify-between rounded-lg border px-3.5 py-2.5 transition-colors ${
                      loaded
                        ? 'border-emerald-200 bg-emerald-50/40'
                        : 'border-slate-200 bg-slate-50/60'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <p className="truncate font-mono text-xs font-semibold text-slate-800">{label}</p>
                        {required && (
                          <span className="rounded bg-slate-200/80 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700">
                            Required
                          </span>
                        )}
                      </div>
                      <p className={`mt-0.5 text-[11px] ${loaded ? 'font-medium text-emerald-700' : 'text-slate-500'}`}>
                        {loaded ? `${rowCount} data row(s) loaded` : 'Not selected'}
                      </p>
                    </div>
                    <label className="ml-2 inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 shadow-2xs transition-colors hover:bg-slate-50">
                      <Upload className="h-3 w-3 text-slate-500" />
                      {loaded ? 'Replace' : 'Select'}
                      <input
                        type="file"
                        accept=".csv,.txt,text/csv,text/plain"
                        className="hidden"
                        onChange={(e) => handleLoadSeparateFile(key, e)}
                      />
                    </label>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {parseError && (
          <div className="flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
            <span>{parseError}</span>
          </div>
        )}

        {/* Preview & File Attachment Section */}
        {candidates.length > 0 && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-600 shadow-2xs">
              <div className="flex flex-wrap items-center gap-2">
                <span>
                  Validated <strong className="font-semibold text-slate-900">{candidates.length}</strong> candidate record(s)
                </span>
                <span className="text-slate-300">|</span>
                <span className="font-mono text-[11px] text-slate-500">{detectedTables.join(', ')}</span>
              </div>
              {readyItems.length > 1 && (
                <button
                  type="button"
                  disabled={restoringAll}
                  onClick={handleRestoreAll}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md bg-slate-900 px-3 text-xs font-semibold text-white shadow-2xs transition-colors hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
                >
                  {restoringAll ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RotateCcw className="h-3.5 w-3.5" />}
                  Restore All Ready ({readyItems.length})
                </button>
              )}
            </div>

            <div className="space-y-3">
              {candidates.map((item) => {
                const st = statuses[item.id] || { state: 'idle' };
                const photoFile = photos[item.id] || null;
                const resumeFile = resumes[item.id] || null;
                const unresolvedUsers = hasUnresolvedMissingUsers(item);
                const disabled = !canRestoreItem(item) || restoringAll;

                return (
                  <div
                    key={item.id}
                    className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="space-y-1.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded bg-slate-900 px-2 py-0.5 font-mono text-xs font-semibold text-white">
                            {item.candidate_id}
                          </span>
                          <h4 className="text-sm font-bold text-slate-900">{item.full_name}</h4>
                          <span className="rounded-md border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                            {item.current_stage.replace(/_/g, ' ')}
                          </span>
                        </div>
                        <p className="text-xs text-slate-600">
                          {item.phone}
                          {item.email ? ` · ${item.email}` : ''}
                          {' · '}
                          {item.branch_location || '—'}
                          {' · '}
                          {item.position_applied_for}
                        </p>
                        <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-[11px] text-slate-500">
                          {[
                            ['stage_history', item.counts.stage_history],
                            ['evaluations', item.counts.evaluations],
                            ['documents', item.counts.documents],
                            ['comms', item.counts.communications],
                            ['logs', item.counts.activity_logs],
                            ['profile', item.counts.candidate_profiles],
                          ].map(([tableName, count]) => (
                            <span
                              key={String(tableName)}
                              className="rounded border border-slate-200/80 bg-slate-50 px-1.5 py-0.5 font-mono tabular-nums"
                            >
                              {tableName}: <strong className="text-slate-700">{count}</strong>
                            </span>
                          ))}
                        </div>
                      </div>

                      <div className="flex items-center gap-2">
                        {st.state === 'restored' ? (
                          <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-800">
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            {st.message || 'Restored'}
                          </span>
                        ) : (
                          <button
                            type="button"
                            disabled={disabled}
                            onClick={() => restoreOne(item)}
                            className="inline-flex h-8.5 items-center gap-1.5 rounded-md bg-slate-900 px-3.5 text-xs font-semibold text-white shadow-2xs transition-colors hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-45 cursor-pointer"
                          >
                            {st.state === 'restoring' && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                            {st.state === 'restoring' ? 'Restoring…' : 'Restore Record'}
                          </button>
                        )}
                      </div>
                    </div>

                    {item.conflict_reason && (
                      <div className="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
                        <strong>Conflict:</strong> {item.conflict_reason}
                      </div>
                    )}

                    {item.missing_user_ids.length > 0 && st.state !== 'restored' && (
                      <div
                        className={`rounded-lg border px-3.5 py-3 text-xs space-y-2.5 ${
                          unresolvedUsers
                            ? 'border-amber-200 bg-amber-50/80 text-amber-950'
                            : 'border-slate-200 bg-slate-50 text-slate-800'
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold">
                            {unresolvedUsers
                              ? 'Old HR login ID missing from current database — choose how to resolve:'
                              : 'Missing HR login ID resolution selected'}
                          </span>
                          <span className="text-[11px] opacity-75">
                            Candidate links stay 100% intact
                          </span>
                        </div>

                        <div className="space-y-2">
                          {item.missing_user_ids.map((uid) => (
                            <div
                              key={uid}
                              className="flex flex-col gap-1.5 sm:flex-row sm:items-center sm:justify-between rounded-md border border-slate-200/80 bg-white px-3 py-2"
                            >
                              <span className="font-mono text-[11px] text-slate-700 break-all">
                                {uid}
                              </span>
                              <select
                                aria-label={`Resolve missing HR user ${uid}`}
                                value={userResolutions[uid] || ''}
                                onChange={(e) =>
                                  setUserResolutions((prev) => ({
                                    ...prev,
                                    [uid]: e.target.value,
                                  }))
                                }
                                className="h-8 rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-800 focus:border-slate-500 focus:outline-none sm:max-w-xs"
                              >
                                <option value="">Select resolution (required)…</option>
                                <option value={UNLINK_USER_SENTINEL}>
                                  Safely leave HR user blank (Recommended if account deleted)
                                </option>
                                {availableUsers.length > 0 && (
                                  <optgroup label="Map to an active HR user">
                                    {availableUsers.map((u) => (
                                      <option key={u.id} value={u.id}>
                                        {u.full_name} · {u.role}
                                        {u.branch_location ? ` (${u.branch_location})` : ''}
                                        {!u.is_active ? ' [inactive]' : ''}
                                      </option>
                                    ))}
                                  </optgroup>
                                )}
                              </select>
                            </div>
                          ))}
                        </div>

                        {item.counts.stage_history > 0 && (
                          <p className="text-[11px] text-slate-600">
                            Note: Only <code className="font-mono">stage_history</code> requires a user ID; leaving it blank uses your Admin account for stage history attribution only.
                          </p>
                        )}
                      </div>
                    )}

                    {st.state === 'error' && st.message && (
                      <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-800">
                        {st.message}
                      </div>
                    )}

                    {/* File Pickers */}
                    {st.state !== 'restored' && (
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 pt-1">
                        <label className={`flex cursor-pointer items-center justify-between rounded-lg border px-3 py-2.5 transition-colors ${
                          photoFile
                            ? 'border-emerald-200 bg-emerald-50/40'
                            : 'border-dashed border-slate-300 bg-slate-50/60 hover:bg-slate-100/70'
                        }`}>
                          <div className="flex min-w-0 items-center gap-2.5">
                            <ImageIcon className={`h-4 w-4 shrink-0 ${photoFile ? 'text-emerald-600' : 'text-slate-500'}`} />
                            <div className="min-w-0">
                              <p className="truncate text-xs font-semibold text-slate-800">
                                {photoFile ? photoFile.name : 'Attach Photo (.jpg / .png)'}
                              </p>
                              <p className="truncate font-mono text-[10px] text-slate-500">
                                {item.expected_photo_path
                                  ? `Expected: ${item.expected_photo_path.split('/').pop()}`
                                  : 'Optional'}
                              </p>
                            </div>
                          </div>
                          <span className="ml-2 shrink-0 rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                            {photoFile ? 'Change' : 'Browse'}
                          </span>
                          <input
                            type="file"
                            accept="image/jpeg,image/png,image/webp"
                            className="hidden"
                            onChange={(e) => {
                              const file = e.target.files?.[0] || null;
                              setPhotos((prev) => ({ ...prev, [item.id]: file }));
                            }}
                          />
                        </label>

                        <label className={`flex cursor-pointer items-center justify-between rounded-lg border px-3 py-2.5 transition-colors ${
                          resumeFile
                            ? 'border-emerald-200 bg-emerald-50/40'
                            : 'border-dashed border-slate-300 bg-slate-50/60 hover:bg-slate-100/70'
                        }`}>
                          <div className="flex min-w-0 items-center gap-2.5">
                            <FileText className={`h-4 w-4 shrink-0 ${resumeFile ? 'text-emerald-600' : 'text-slate-500'}`} />
                            <div className="min-w-0">
                              <p className="truncate text-xs font-semibold text-slate-800">
                                {resumeFile ? resumeFile.name : 'Attach Resume (.pdf / .docx)'}
                              </p>
                              <p className="truncate font-mono text-[10px] text-slate-500">
                                {item.expected_resume_file_name
                                  ? `Expected: ${item.expected_resume_file_name}`
                                  : 'Optional'}
                              </p>
                            </div>
                          </div>
                          <span className="ml-2 shrink-0 rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                            {resumeFile ? 'Change' : 'Browse'}
                          </span>
                          <input
                            type="file"
                            accept=".pdf,.doc,.docx,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                            className="hidden"
                            onChange={(e) => {
                              const file = e.target.files?.[0] || null;
                              setResumes((prev) => ({ ...prev, [item.id]: file }));
                            }}
                          />
                        </label>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
