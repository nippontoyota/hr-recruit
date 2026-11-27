import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button, Input, Select, Modal } from '../ui';
import { AlertTriangle, ArrowRight, CheckCircle2, UserPlus } from 'lucide-react';
import { createCandidate } from '../../api/candidates';
import { CANDIDATE_DEPARTMENTS } from '../../types';
import { getBrandBranches, formatBranchName } from '../../lib/branding';
import { useAuth } from '../../auth';
import { validateBasicCandidateForm } from '../../lib/validatePreForm';
import { SOURCE_OPTIONS, SOURCE_REFERENCE_LABELS, sourceNeedsReference } from '../../lib/candidateSources';
import { cn } from '../../lib/utils';

const OPENING_TYPES = ['New opening', 'Replacement'] as const;


interface AddCandidateFormProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess: () => void;
}

export function AddCandidateForm({ isOpen, onClose, onSuccess }: AddCandidateFormProps) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [experience, setExperience] = useState('Fresher');
  const [source, setSource] = useState('');
  const [sourceReference, setSourceReference] = useState('');
  const [department, setDepartment] = useState('');
  const [openingType, setOpeningType] = useState('');
  const [branchLocation, setBranchLocation] = useState('');
  
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [phoneTouched, setPhoneTouched] = useState(false);
  const [formError, setFormError] = useState('');
  const [duplicateWarning, setDuplicateWarning] = useState<{ id: string, originalId: string | null } | null>(null);

  const phoneValid = /^[6-9]\d{9}$/.test(phone);
  const phoneError =
    phoneTouched && !phoneValid
      ? phone.length === 0
        ? 'Phone number is required.'
        : phone.length < 10
          ? `Enter all 10 digits (${phone.length}/10).`
          : 'Enter a valid 10-digit Indian mobile number (starts with 6–9).'
      : '';

  const resetForm = () => {
    setFullName('');
    setPhone('');
    setPhoneTouched(false);
    setExperience('Fresher');
    setSource('');
    setSourceReference('');
    setDepartment('');
    setOpeningType('');
    setBranchLocation('');
    setFormError('');
    setDuplicateWarning(null);
  };

  const handleClose = () => {
    resetForm();
    onClose();
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setPhoneTouched(true);

    if (!phoneValid) {
      setFormError(
        phone.length !== 10
          ? 'Phone number must be exactly 10 digits.'
          : 'Phone number must be a valid 10-digit Indian mobile number (starts with 6–9).'
      );
      return;
    }

    const validationError = validateBasicCandidateForm({
      fullName,
      phone,
      email: '',
      emailRequired: false,
      experience,
      source,
      sourceRequired: true,
    });
    if (validationError) {
      setFormError(validationError);
      return;
    }
    if (!department.trim()) {
      setFormError('Department is required.');
      return;
    }
    if (!openingType) {
      setFormError('Opening type is required.');
      return;
    }

    setIsSubmitting(true);
    setFormError('');

    try {
      const normalizedPhone = phone;
      const newCandidate = await createCandidate({
        full_name: fullName.trim(),
        phone: normalizedPhone,
        email: undefined,
        source,
        source_reference: sourceNeedsReference(source)
          ? sourceReference.trim() || undefined
          : undefined,
        experience: experience,
        department: department.trim() || undefined,
        opening_type: openingType,
        branch_location: branchLocation || undefined,
      } as any);

      if (newCandidate.is_duplicate_flagged) {
        setDuplicateWarning({
          id: newCandidate.id,
          originalId: newCandidate.duplicate_of_candidate_id || null
        });
      } else {
        onSuccess();
        handleClose();
      }
    } catch (err: any) {
      setFormError(typeof err?.response?.data?.detail === 'string' ? err.response.data.detail : (err?.response?.data?.detail?.[0]?.msg || err.message || 'Failed to create candidate.'));
    } finally {
      setIsSubmitting(false);
    }
  };

  if (duplicateWarning) {
    return (
      <Modal
        isOpen={isOpen}
        onClose={handleClose}
        title="Duplicate Detected"
        description="A matching candidate profile already exists."
        size="sm"
      >
        <div className="p-5 space-y-4 bg-white">
          <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3.5">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
              <div>
                <h3 className="text-sm font-semibold text-amber-950">Candidate flagged as duplicate</h3>
                <p className="text-xs text-amber-800 mt-1 leading-relaxed">
                  A candidate with this phone number or email already exists in the system.
                  The new record has been created and flagged for review.
                </p>
              </div>
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-3 border-t border-slate-100">
            {duplicateWarning.originalId && (
              <Button
                variant="secondary"
                size="sm"
                className="rounded-lg"
                onClick={() => {
                  handleClose();
                  navigate(`/candidates/${duplicateWarning.originalId}`);
                }}
              >
                View Original
              </Button>
            )}
            <Button
              variant="primary"
              size="sm"
              className="rounded-lg"
              onClick={() => {
                handleClose();
                onSuccess();
                navigate(`/candidates/${duplicateWarning.id}`);
              }}
            >
              Continue to Record
              <ArrowRight className="w-4 h-4 ml-1.5" />
            </Button>
          </div>
        </div>
      </Modal>
    );
  }

  return (
    <Modal
      isOpen={isOpen}
      onClose={handleClose}
      title="Add Candidate"
      size="md"
      hideCloseButton
    >
      <form onSubmit={handleSubmit} className="p-6 space-y-5 bg-white">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="candidate-full-name" className="block text-xs font-semibold text-slate-700 mb-1.5">
              Full Name <span className="text-red-600">*</span>
            </label>
            <Input
              id="candidate-full-name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              required
              maxLength={100}
              className="h-11 min-h-0 rounded-lg border-slate-200 bg-white focus:border-slate-400"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label htmlFor="candidate-phone" className="block text-xs font-semibold text-slate-700">
                Phone Number <span className="text-red-600">*</span>
              </label>
              <span className={cn('text-[11px] font-medium tabular-nums', phoneValid ? 'text-emerald-600' : 'text-slate-400')}>
                {phone.length}/10
              </span>
            </div>
            <div
              className={cn(
                'flex items-center rounded-lg border bg-white overflow-hidden transition-colors focus-within:ring-2 focus-within:ring-primary/15',
                phoneError ? 'border-red-400 focus-within:border-red-500' : 'border-slate-200 focus-within:border-primary'
              )}
            >
              <span className="flex h-11 shrink-0 items-center border-r border-slate-200 bg-slate-50 px-3 text-xs font-semibold text-slate-600 select-none">
                +91
              </span>
              <input
                id="candidate-phone"
                type="tel"
                value={phone}
                onChange={(e) => {
                  const rawDigits = e.target.value.replace(/\D/g, '');
                  const stripped =
                    rawDigits.length === 12 && rawDigits.startsWith('91') && /^[6-9]/.test(rawDigits.slice(2))
                      ? rawDigits.slice(2)
                      : rawDigits.length === 11 && rawDigits.startsWith('0') && /^[6-9]/.test(rawDigits.slice(1))
                        ? rawDigits.slice(1)
                        : rawDigits;
                  const digits = stripped.slice(0, 10);
                  setPhone(digits);
                  if (digits.length === 10) setPhoneTouched(true);
                }}
                onBlur={() => setPhoneTouched(true)}
                required
                inputMode="numeric"
                pattern="[6-9][0-9]{9}"
                aria-invalid={Boolean(phoneError) || undefined}
                className="h-11 w-full bg-transparent px-3 text-sm font-medium text-slate-900 focus:outline-none tabular-nums"
              />
              {phoneValid && (
                <CheckCircle2 className="mr-3 h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
              )}
            </div>
            {phoneError && (
              <p className="mt-1 text-[11px] font-medium text-red-600">{phoneError}</p>
            )}
          </div>

          <div>
            <label htmlFor="candidate-experience" className="block text-xs font-semibold text-slate-700 mb-1.5">
              Experience <span className="text-red-600">*</span>
            </label>
            <Select
              id="candidate-experience"
              value={experience}
              onChange={(e) => setExperience(e.target.value)}
              required
              searchable={false}
              avoidCollisions={false}
              className="h-11 min-h-0 rounded-lg border-slate-200 bg-white text-sm"
            >
              <option value="Fresher">Fresher</option>
              <option value="Experienced">Experienced</option>
            </Select>
          </div>

          <div>
            <label htmlFor="candidate-source" className="block text-xs font-semibold text-slate-700 mb-1.5">
              Source <span className="text-red-600">*</span>
            </label>
            <Select
              id="candidate-source"
              value={source}
              onChange={(e) => {
                setSource(e.target.value);
                if (!sourceNeedsReference(e.target.value)) {
                  setSourceReference('');
                }
              }}
              required
              searchable={false}
              avoidCollisions={false}
              menuClassName="max-h-56"
              className="h-11 min-h-0 rounded-lg border-slate-200 bg-white text-sm"
            >
              <option value="">Select Source</option>
              {SOURCE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </Select>
          </div>

          {sourceNeedsReference(source) && (
            <div className="sm:col-span-2">
              <label htmlFor="candidate-source-reference" className="block text-xs font-semibold text-slate-700 mb-1.5">
                {SOURCE_REFERENCE_LABELS[source]}
              </label>
              <Input
                id="candidate-source-reference"
                value={sourceReference}
                onChange={(e) => setSourceReference(e.target.value)}
                maxLength={100}
                className="h-11 min-h-0 rounded-lg border-slate-200 bg-white focus:border-slate-400"
              />
            </div>
          )}

          <div>
            <label htmlFor="candidate-department" className="block text-xs font-semibold text-slate-700 mb-1.5">
              Department <span className="text-red-600">*</span>
            </label>
            <Select
              id="candidate-department"
              value={department}
              onChange={(e) => setDepartment(e.target.value)}
              required
              searchable={false}
              avoidCollisions={false}
              menuClassName="max-h-52"
              className="h-11 min-h-0 rounded-lg border-slate-200 bg-white text-sm"
            >
              <option value="" disabled>Select Department</option>
              {CANDIDATE_DEPARTMENTS.map((d) => (
                <option key={d} value={d}>{d}</option>
              ))}
            </Select>
          </div>

          <div>
            <label htmlFor="candidate-opening-type" className="block text-xs font-semibold text-slate-700 mb-1.5">
              Opening Type <span className="text-red-600">*</span>
            </label>
            <Select
              id="candidate-opening-type"
              value={openingType}
              onChange={(e) => setOpeningType(e.target.value)}
              required
              searchable={false}
              avoidCollisions={false}
              className="h-11 min-h-0 rounded-lg border-slate-200 bg-white text-sm"
            >
              <option value="">Select Opening Type</option>
              {OPENING_TYPES.map((option) => (
                <option key={option} value={option}>{option}</option>
              ))}
            </Select>
          </div>

          {user?.role !== 'LOCAL_HR' && (
            <div className="sm:col-span-2">
              <label htmlFor="candidate-branch" className="block text-xs font-semibold text-slate-700 mb-1.5">
                Branch Location
              </label>
              <Select
                id="candidate-branch"
                value={branchLocation}
                onChange={(e) => setBranchLocation(e.target.value)}
                searchable={false}
                avoidCollisions={false}
                menuClassName="max-h-52"
                className="h-11 min-h-0 rounded-lg border-slate-200 bg-white text-sm"
              >
                <option value="">Select branch</option>
                {getBrandBranches(user?.brand).map(branch => (
                  <option key={branch} value={branch}>{formatBranchName(branch)}</option>
                ))}
              </Select>
            </div>
          )}
        </div>

        {formError && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700" role="alert">
            {formError}
          </div>
        )}

        <div className="flex items-center justify-end gap-2.5 pt-4 border-t border-slate-100">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={handleClose}
            disabled={isSubmitting}
            className="rounded-lg px-4 cursor-pointer"
          >
            Cancel
          </Button>
          <Button
            type="submit"
            variant="primary"
            size="sm"
            isLoading={isSubmitting}
            className="rounded-lg bg-emerald-600 hover:bg-emerald-700 px-4 text-white cursor-pointer"
          >
            {!isSubmitting && <UserPlus className="w-4 h-4 mr-1.5" />}
            Create Candidate
          </Button>
        </div>
      </form>
    </Modal>
  );
}
