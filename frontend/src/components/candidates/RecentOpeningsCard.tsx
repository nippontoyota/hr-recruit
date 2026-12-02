import { useEffect, useState, useMemo } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  MapPin,
  Pencil,
  Trash2,
  Sparkles,
  ChevronDown,
  Eye,
  EyeOff,
} from 'lucide-react';
import { toast } from 'sonner';
import { Button, Input, Modal, Select } from '../ui';
import { useAuth } from '../../auth';
import { CANDIDATE_DEPARTMENTS } from '../../types';
import { getBrandBranches, formatBranchName } from '../../lib/branding';
import { extractError, isAbortError } from '../../lib/utils';
import {
  createOpening,
  deleteOpening,
  listOpenings,
  updateOpening,
  type JobOpening,
  type JobOpeningInput,
} from '../../api/openings';

const EMPTY_FORM: JobOpeningInput = {
  position: '',
  department: '',
  location: '',
  headcount: 1,
};

const INITIAL_VISIBLE_COUNT = 4;

interface OpeningTone {
  card: string;
  slot: string;
  pin: string;
}

function getOpeningTone(department: string): OpeningTone {
  const d = (department || '').toLowerCase();
  if (d.includes('sales')) {
    return {
      card: 'border-indigo-200/80 bg-indigo-50/65 hover:border-indigo-300 hover:bg-indigo-50',
      slot: 'bg-indigo-600/12 text-indigo-700',
      pin: 'text-indigo-500',
    };
  }
  if (d.includes('service')) {
    return {
      card: 'border-emerald-200/80 bg-emerald-50/65 hover:border-emerald-300 hover:bg-emerald-50',
      slot: 'bg-emerald-600/12 text-emerald-700',
      pin: 'text-emerald-500',
    };
  }
  if (d.includes('cr') || d.includes('call centre') || d.includes('customer')) {
    return {
      card: 'border-amber-200/80 bg-amber-50/70 hover:border-amber-300 hover:bg-amber-50',
      slot: 'bg-amber-600/12 text-amber-800',
      pin: 'text-amber-600',
    };
  }
  if (d.includes('hr') || d.includes('admin') || d.includes('training')) {
    return {
      card: 'border-violet-200/80 bg-violet-50/65 hover:border-violet-300 hover:bg-violet-50',
      slot: 'bg-violet-600/12 text-violet-700',
      pin: 'text-violet-500',
    };
  }
  if (d.includes('account') || d.includes('finance') || d.includes('purchase')) {
    return {
      card: 'border-sky-200/80 bg-sky-50/65 hover:border-sky-300 hover:bg-sky-50',
      slot: 'bg-sky-600/12 text-sky-700',
      pin: 'text-sky-500',
    };
  }
  return {
    card: 'border-rose-200/80 bg-rose-50/60 hover:border-rose-300 hover:bg-rose-50',
    slot: 'bg-rose-600/12 text-rose-700',
    pin: 'text-rose-500',
  };
}

export function RecentOpeningsCard() {
  const { user } = useAuth();
  const canManage = user?.role === 'HO_HR' || user?.role === 'ADMIN';
  const canView = user?.role === 'HO_HR' || user?.role === 'LOCAL_HR' || user?.role === 'ADMIN';

  const reduceMotion = useReducedMotion();
  const [openings, setOpenings] = useState<JobOpening[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [isOpeningsVisible, setIsOpeningsVisible] = useState<boolean>(false);
  const [isExpanded, setIsExpanded] = useState<boolean>(false);

  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<JobOpening | null>(null);
  const [form, setForm] = useState<JobOpeningInput>(EMPTY_FORM);
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);
  const [toDelete, setToDelete] = useState<JobOpening | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (!canView) return;
    let cancelled = false;
    setLoading(true);
    setLoadError('');
    listOpenings()
      .then((rows) => {
        if (!cancelled) setOpenings(rows);
      })
      .catch((err) => {
        if (cancelled || isAbortError(err)) return;
        const message = extractError(err, 'Failed to load openings');
        setLoadError(message);
        toast.error(message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [canView]);

  function retryLoad() {
    setLoading(true);
    setLoadError('');
    listOpenings(true)
      .then((rows) => setOpenings(rows))
      .catch((err) => {
        if (isAbortError(err)) return;
        const message = extractError(err, 'Failed to load openings');
        setLoadError(message);
        toast.error(message);
      })
      .finally(() => setLoading(false));
  }

  const primaryOpenings = useMemo(
    () => openings.slice(0, INITIAL_VISIBLE_COUNT),
    [openings],
  );
  const extraOpenings = useMemo(
    () => openings.slice(INITIAL_VISIBLE_COUNT),
    [openings],
  );

  if (!canView) return null;
  if (!canManage && !loading && openings.length === 0) return null;

  function openCreate() {
    setEditing(null);
    setForm(EMPTY_FORM);
    setFormError('');
    setFormOpen(true);
  }

  function openEdit(row: JobOpening) {
    setEditing(row);
    setForm({
      position: row.position,
      department: row.department,
      location: row.location,
      headcount: row.headcount,
      brand: row.brand,
    });
    setFormError('');
    setFormOpen(true);
  }

  function closeForm() {
    if (saving) return;
    setFormOpen(false);
    setEditing(null);
    setFormError('');
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const position = form.position.trim();
    if (!position) {
      setFormError('Position is required.');
      return;
    }
    if (!form.department) {
      setFormError('Department is required.');
      return;
    }
    if (!form.location) {
      setFormError('Location is required.');
      return;
    }
    const headcount = Number(form.headcount);
    if (!Number.isInteger(headcount) || headcount < 1) {
      setFormError('Number of openings must be at least 1.');
      return;
    }

    setSaving(true);
    setFormError('');
    const payload: JobOpeningInput = {
      position,
      department: form.department,
      location: form.location,
      headcount,
      brand: user?.brand,
    };
    try {
      if (editing) {
        const updated = await updateOpening(editing.id, payload);
        setOpenings((prev) => prev.map((row) => (row.id === updated.id ? updated : row)));
        toast.success('Opening updated');
      } else {
        const created = await createOpening(payload);
        setOpenings((prev) => [created, ...prev]);
        setIsOpeningsVisible(true);
        toast.success('Opening added');
      }
      setFormOpen(false);
      setEditing(null);
    } catch (err) {
      setFormError(extractError(err, 'Failed to save opening'));
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete() {
    if (!toDelete) return;
    setDeleting(true);
    try {
      await deleteOpening(toDelete.id);
      setOpenings((prev) => prev.filter((row) => row.id !== toDelete.id));
      setToDelete(null);
      toast.success('Opening deleted');
    } catch (err) {
      toast.error(extractError(err, 'Failed to delete opening'));
    } finally {
      setDeleting(false);
    }
  }

  function renderOpeningCard(row: JobOpening, animateDelay = 0, animateEntry = false) {
    const tone = getOpeningTone(row.department);
    return (
      <motion.div
        key={row.id}
        initial={reduceMotion || (!animateEntry && animateDelay === 0) ? false : { opacity: 0, y: 8, scale: 0.985 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={reduceMotion ? { duration: 0.01 } : { duration: 0.24, delay: animateDelay, ease: [0.22, 1, 0.36, 1] }}
        title={`${row.position} · ${row.department} · ${formatBranchName(row.location)}`}
        className={`group flex min-h-[88px] flex-col justify-between rounded-xl border px-4 py-3.5 shadow-2xs transition-colors duration-150 ${tone.card}`}
      >
        <div className="flex items-start justify-between gap-3">
          <span className="font-semibold text-[15px] text-slate-900 leading-snug">
            {row.position}
          </span>
          <div className="flex shrink-0 items-center gap-1.5">
            <span className={`inline-flex shrink-0 items-center rounded-md px-2 py-1 text-xs font-semibold tabular-nums leading-none ${tone.slot}`}>
              {row.headcount} {row.headcount === 1 ? 'slot' : 'slots'}
            </span>
            {canManage && (
              <div className="flex shrink-0 items-center gap-0.5 opacity-60 group-hover:opacity-100 transition-opacity">
                <button
                  type="button"
                  className="p-1 text-slate-500 hover:text-slate-900 hover:bg-white/80 rounded-md transition-colors cursor-pointer"
                  title={`Edit ${row.position}`}
                  onClick={() => openEdit(row)}
                >
                  <Pencil className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  className="p-1 text-slate-500 hover:text-red-600 hover:bg-white/80 rounded-md transition-colors cursor-pointer"
                  title={`Delete ${row.position}`}
                  onClick={() => setToDelete(row)}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs font-medium text-slate-600">
          <span>{row.department}</span>
          <span aria-hidden="true" className="text-slate-300">·</span>
          <span className="inline-flex items-center gap-1 text-slate-700">
            <MapPin className={`h-3.5 w-3.5 shrink-0 ${tone.pin}`} />
            <span>{formatBranchName(row.location)}</span>
          </span>
        </div>
      </motion.div>
    );
  }

  return (
    <section aria-labelledby="active-openings-heading" className="mx-auto w-full max-w-3xl">
      <div className="flex flex-wrap items-center justify-between gap-3 px-0.5">
        <div className="flex items-center gap-2">
          <h2 id="active-openings-heading" className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Openings
          </h2>
          {!loading && openings.length > 0 && (
            <span className="inline-flex items-center rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600 tabular-nums">
              {openings.length}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <motion.button
            type="button"
            whileTap={reduceMotion ? undefined : { scale: 0.97 }}
            onClick={() => setIsOpeningsVisible((prev) => !prev)}
            aria-expanded={isOpeningsVisible}
            aria-controls="openings-panel"
            className={`inline-flex h-9 items-center gap-1.5 rounded-full border px-3.5 text-xs font-semibold transition-colors cursor-pointer ${
              isOpeningsVisible
                ? 'border-slate-300 bg-slate-100/90 text-slate-800 hover:bg-slate-200/70'
                : 'border-slate-200 bg-white text-slate-700 shadow-2xs hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900'
            }`}
          >
            {isOpeningsVisible ? (
              <EyeOff className="h-3.5 w-3.5 text-slate-500" />
            ) : (
              <Eye className="h-3.5 w-3.5 text-slate-500" />
            )}
            <span>{isOpeningsVisible ? 'Hide' : 'Show'}</span>
            <motion.span
              animate={{ rotate: isOpeningsVisible ? 180 : 0 }}
              transition={reduceMotion ? { duration: 0.01 } : { duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
              className="inline-flex text-slate-400"
            >
              <ChevronDown className="h-3.5 w-3.5" />
            </motion.span>
          </motion.button>
          {canManage && (
            <button
              type="button"
              onClick={openCreate}
              className="inline-flex h-9 items-center rounded-sm bg-blue-600 px-4 text-xs font-semibold text-white shadow-2xs transition-colors hover:bg-blue-700 active:scale-[0.98] cursor-pointer"
            >
              Post an Opening
            </button>
          )}
        </div>
      </div>

      <AnimatePresence initial={false}>
        {isOpeningsVisible && (
          <motion.div
            id="openings-panel"
            key="openings-panel"
            initial={reduceMotion ? false : { height: 0, opacity: 0, y: -6 }}
            animate={{ height: 'auto', opacity: 1, y: 0 }}
            exit={reduceMotion ? { opacity: 0 } : { height: 0, opacity: 0, y: -4 }}
            transition={
              reduceMotion
                ? { duration: 0.01 }
                : {
                    height: { duration: 0.3, ease: [0.22, 1, 0.36, 1] },
                    opacity: { duration: 0.22, ease: 'easeOut' },
                    y: { duration: 0.26, ease: [0.22, 1, 0.36, 1] },
                  }
            }
            className="overflow-hidden"
          >
            <div className="pt-3">
              {loading ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                  {[1, 2, 3, 4].map((i) => (
                    <div
                      key={i}
                      className="h-[88px] rounded-xl border border-slate-200/80 bg-slate-50/70 animate-pulse"
                    />
                  ))}
                </div>
              ) : loadError ? (
                <div className="flex flex-col items-center justify-center rounded-xl border border-amber-200 bg-amber-50/60 px-6 py-6 text-center text-sm text-amber-950">
                  <p className="font-semibold">Could not load openings</p>
                  <p className="mt-0.5 text-xs text-amber-800">{loadError}</p>
                  <button
                    type="button"
                    onClick={retryLoad}
                    className="mt-3 rounded-sm border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-50 transition-colors cursor-pointer"
                  >
                    Retry
                  </button>
                </div>
              ) : openings.length === 0 ? (
                <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/60 px-6 py-7 text-center text-sm text-slate-500">
                  <Sparkles className="mb-2 h-5 w-5 text-slate-400" />
                  <p className="font-medium text-slate-700">No active openings posted yet</p>
                  <p className="mt-0.5 text-xs text-slate-500">Post a role above to share current hiring slots across branches.</p>
                </div>
              ) : (
                <div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                    {primaryOpenings.map((row, idx) =>
                      renderOpeningCard(row, Math.min(idx * 0.04, 0.12), true),
                    )}
                  </div>

                  <AnimatePresence initial={false}>
                    {isExpanded && extraOpenings.length > 0 && (
                      <motion.div
                        key="extra-openings"
                        initial={reduceMotion ? false : { height: 0, opacity: 0 }}
                        animate={{ height: 'auto', opacity: 1 }}
                        exit={reduceMotion ? { opacity: 0 } : { height: 0, opacity: 0 }}
                        transition={reduceMotion ? { duration: 0.01 } : { duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
                        className="overflow-hidden"
                      >
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 pt-3.5">
                          {extraOpenings.map((row, idx) =>
                            renderOpeningCard(row, Math.min((idx + 1) * 0.035, 0.14), true),
                          )}
                        </div>
                      </motion.div>
                    )}
                  </AnimatePresence>

                  {extraOpenings.length > 0 && (
                    <div className="text-center pt-3">
                      <motion.button
                        type="button"
                        whileTap={reduceMotion ? undefined : { scale: 0.97 }}
                        onClick={() => setIsExpanded((prev) => !prev)}
                        aria-expanded={isExpanded}
                        className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-medium text-slate-600 hover:text-slate-900 bg-slate-50 hover:bg-slate-100 border border-slate-200 rounded-full transition-colors cursor-pointer"
                      >
                        <motion.span
                          animate={{ rotate: isExpanded ? 180 : 0 }}
                          transition={reduceMotion ? { duration: 0.01 } : { duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
                          className="inline-flex"
                        >
                          <ChevronDown className="h-3.5 w-3.5" />
                        </motion.span>
                        <span>
                          {isExpanded
                            ? 'Show fewer'
                            : `Show all ${openings.length} (+${extraOpenings.length})`}
                        </span>
                      </motion.button>
                    </div>
                  )}
                </div>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Edit/Add Modal */}
      <Modal
        isOpen={formOpen}
        onClose={closeForm}
        title={editing ? 'Edit Job Opening' : 'Add New Job Opening'}
        size="md"
      >
        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          <div>
            <label htmlFor="opening-position" className="mb-1.5 block text-xs font-bold uppercase tracking-wider text-slate-700">
              Job Position <span className="text-red-500">*</span>
            </label>
            <Input
              id="opening-position"
              placeholder="e.g. Sales Executive, Technician"
              value={form.position}
              onChange={(e) => setForm((prev) => ({ ...prev, position: e.target.value }))}
              maxLength={100}
              required
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div>
              <label htmlFor="opening-department" className="mb-1.5 block text-xs font-bold uppercase tracking-wider text-slate-700">
                Department <span className="text-red-500">*</span>
              </label>
              <Select
                id="opening-department"
                value={form.department}
                onChange={(e) => setForm((prev) => ({ ...prev, department: e.target.value }))}
                required
              >
                <option value="" disabled>
                  Select department
                </option>
                {CANDIDATE_DEPARTMENTS.map((department) => (
                  <option key={department} value={department}>
                    {department}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label htmlFor="opening-location" className="mb-1.5 block text-xs font-bold uppercase tracking-wider text-slate-700">
                Branch Location <span className="text-red-500">*</span>
              </label>
              <Select
                id="opening-location"
                value={form.location}
                onChange={(e) => setForm((prev) => ({ ...prev, location: e.target.value }))}
                required
              >
                <option value="" disabled>
                  Select location
                </option>
                {getBrandBranches(user?.brand).map((branch) => (
                  <option key={branch} value={branch}>
                    {formatBranchName(branch)}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <div>
            <label htmlFor="opening-headcount" className="mb-1.5 block text-xs font-bold uppercase tracking-wider text-slate-700">
              Number of Openings / Slots <span className="text-red-500">*</span>
            </label>
            <Input
              id="opening-headcount"
              type="number"
              min={1}
              max={999}
              value={form.headcount}
              onChange={(e) => setForm((prev) => ({ ...prev, headcount: Number(e.target.value) }))}
              required
            />
          </div>
          {formError && (
            <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-xs font-medium text-red-700" role="alert">
              {formError}
            </div>
          )}
          <div className="flex justify-end gap-2.5 border-t border-slate-200 pt-4">
            <button
              type="button"
              className="px-4 py-2 text-xs font-bold text-slate-700 bg-white hover:bg-slate-50 border border-slate-300 rounded-lg shadow-2xs transition-colors cursor-pointer"
              onClick={closeForm}
              disabled={saving}
            >
              Cancel
            </button>
            <Button
              type="submit"
              variant="primary"
              isLoading={saving}
              className="px-4 py-2 text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white rounded-lg shadow-xs"
            >
              {editing ? 'Save Changes' : 'Post Opening'}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Delete Confirmation Modal */}
      <Modal
        isOpen={!!toDelete}
        onClose={() => !deleting && setToDelete(null)}
        size="sm"
      >
        <div className="p-6 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-red-100 text-red-600 ring-8 ring-red-50 mb-4">
            <Trash2 className="h-6 w-6" />
          </div>

          <h3 className="text-lg font-black text-slate-900 mb-1.5">
            Delete Job Opening?
          </h3>

          <p className="text-xs text-slate-500 mb-4 leading-relaxed">
            Are you sure you want to remove this opening? Branch HR will no longer see this vacancy.
          </p>

          {toDelete && (
            <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 mb-5 text-left">
              <div className="font-bold text-slate-900 text-xs truncate">{toDelete.position}</div>
              <div className="text-[11px] text-slate-500 mt-1 flex flex-wrap items-center gap-1.5">
                <span className="font-medium text-slate-700">{toDelete.department}</span>
                <span>•</span>
                <span className="font-medium text-slate-700">{formatBranchName(toDelete.location)}</span>
                <span>•</span>
                <span className="font-bold text-blue-700">{toDelete.headcount} {toDelete.headcount === 1 ? 'Slot' : 'Slots'}</span>
              </div>
            </div>
          )}

          <div className="flex items-center justify-end gap-2.5 pt-2">
            <button
              type="button"
              className="px-4 py-2 text-xs font-bold text-slate-700 bg-white hover:bg-slate-50 border border-slate-300 rounded-lg shadow-2xs transition-colors cursor-pointer"
              onClick={() => setToDelete(null)}
              disabled={deleting}
            >
              Cancel
            </button>
            <Button
              type="button"
              variant="danger"
              isLoading={deleting}
              onClick={() => void handleDelete()}
              className="px-4 py-2 text-xs font-bold bg-red-600 hover:bg-red-700 text-white rounded-lg shadow-xs"
            >
              Delete Opening
            </Button>
          </div>
        </div>
      </Modal>
    </section>
  );
}
