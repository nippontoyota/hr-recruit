import { useRef, useState } from 'react';
import { Printer, FileSpreadsheet, Pencil } from 'lucide-react';
import { usePrint } from '../../hooks/usePrint';
import { Button, Input, Modal } from '../ui';
import type { Candidate } from '../../types';
import { SalarySheetUpload } from './SalarySheetUpload';
import { SalaryProposalSheetDocument } from './SalaryProposalSheetDocument';
import { updateSalaryData } from '../../api/candidates';
import { toJoinDateInput } from '../../lib/offerLetter';
import { extractError } from '../../lib/utils';
import { toast } from 'sonner';

interface SalarySheetStageWidgetProps {
  candidate: Candidate;
  onUpdate: (updated?: Candidate) => void;
  isReadOnly?: boolean;
}

interface SalaryEditForm {
  designation: string;
  department: string;
  level: string;
  branch: string;
  proposed_doj: string;
  basic_da: string;
  hra: string;
  travel: string;
  hostel: string;
  children_education: string;
  conveyance: string;
  mobile: string;
  branch_allowance: string;
  fixed_incentive: string;
  incentive_remarks: string;
}

function readNum(sal: Record<string, unknown>, ...keys: string[]): string {
  const folded = Object.fromEntries(
    Object.entries(sal).map(([k, v]) => [k.toLowerCase().replace(/[_\s+&.-]+/g, ' ').trim(), v]),
  );
  for (const key of keys) {
    const norm = key.toLowerCase().replace(/[_\s+&.-]+/g, ' ').trim();
    const raw = sal[key] ?? folded[norm];
    if (raw != null && raw !== '') {
      const n = typeof raw === 'number' ? raw : parseFloat(String(raw).replace(/[^0-9.-]+/g, ''));
      if (!Number.isNaN(n)) return String(n);
    }
  }
  return '0';
}

function readStr(sal: Record<string, unknown>, ...keys: string[]): string {
  const folded = Object.fromEntries(
    Object.entries(sal).map(([k, v]) => [k.toLowerCase().replace(/[_\s+&.-]+/g, ' ').trim(), v]),
  );
  for (const key of keys) {
    const norm = key.toLowerCase().replace(/[_\s+&.-]+/g, ' ').trim();
    const raw = sal[key] ?? folded[norm];
    if (raw != null && String(raw).trim() && String(raw).trim().toLowerCase() !== 'nan') {
      return String(raw).trim();
    }
  }
  return '';
}

function buildInitialSalaryForm(candidate: Candidate): SalaryEditForm {
  const sal = (candidate.salary_data || {}) as Record<string, unknown>;
  const raw = (candidate.profile?.raw_data || {}) as Record<string, unknown>;
  const rawDoj = readStr(sal, 'proposed doj', 'proposed_doj', 'Proposed DOJ') || candidate.profile?.joining_date || '';
  const convVal = (() => {
    const explicit = readNum(sal, 'conveyance', 'conveyance performance allowance', 'conveyance allowance');
    if (explicit !== '0') return explicit;
    for (const [k, v] of Object.entries(sal)) {
      if (k.toLowerCase().includes('conveyance') && v != null && v !== '') {
        const n = typeof v === 'number' ? v : parseFloat(String(v).replace(/[^0-9.-]+/g, ''));
        if (!Number.isNaN(n)) return String(n);
      }
    }
    return '0';
  })();

  return {
    designation: readStr(sal, 'designation') || candidate.position_applied_for || '',
    department: readStr(sal, 'department') || candidate.department || '',
    level: readStr(sal, 'level') || String(raw.level || ''),
    branch: readStr(sal, 'branch') || candidate.branch_location || '',
    proposed_doj: toJoinDateInput(rawDoj) || rawDoj,
    basic_da: readNum(sal, 'basic da', 'basic+da', 'basic'),
    hra: readNum(sal, 'hra'),
    travel: readNum(sal, 'travel'),
    hostel: readNum(sal, 'hostel'),
    children_education: readNum(sal, 'children education'),
    conveyance: convVal,
    mobile: readNum(sal, 'mobile', 'mobile allowance'),
    branch_allowance: readNum(sal, 'branch allowance'),
    fixed_incentive: readNum(sal, 'fixed incentive', 'total incentive', 'others'),
    incentive_remarks: readStr(sal, 'incentive remarks', 'incentive ramarks'),
  };
}

function toMoney(val: string): number {
  const n = parseFloat(val);
  return Number.isFinite(n) && n >= 0 ? n : 0;
}

export function SalarySheetStageWidget({ candidate, onUpdate, isReadOnly = false }: SalarySheetStageWidgetProps) {
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState<SalaryEditForm>(() => buildInitialSalaryForm(candidate));

  const printRef = useRef<HTMLDivElement>(null);
  const handlePrint = usePrint({
    contentRef: printRef,
    documentTitle: `Salary_Proposal_${candidate.full_name.replace(/\s+/g, '_')}`,
    pageStyle: `@page { size: A4 portrait; margin: 0; } html, body { margin: 0; padding: 0; background: white; -webkit-print-color-adjust: exact; print-color-adjust: exact; } .iaf-sheet { width: 210mm !important; min-height: 297mm !important; height: 297mm !important; max-height: 297mm !important; box-sizing: border-box !important; margin: 0 !important; padding: 12mm 12mm !important; box-shadow: none !important; border: none !important; }`,
  });

  const salaryUploaded = !!(candidate.salary_data && Object.keys(candidate.salary_data).length);
  const canEdit = !isReadOnly && salaryUploaded && candidate.current_stage !== 'REJECTED' && candidate.current_stage !== 'HIRED';

  const openEditModal = () => {
    setForm(buildInitialSalaryForm(candidate));
    setEditing(true);
  };

  const basicDa = toMoney(form.basic_da);
  const totalSalary = basicDa + toMoney(form.hra) + toMoney(form.travel) + toMoney(form.hostel) + toMoney(form.children_education);
  const totalAllowance = toMoney(form.conveyance) + toMoney(form.mobile) + toMoney(form.branch_allowance);
  const totalIncentive = toMoney(form.fixed_incentive);
  const grossSalary = totalSalary + totalAllowance + totalIncentive;

  const handleSaveSalary = async () => {
    if (totalSalary <= 0) {
      toast.error('Total Salary (Basic + DA and salary components) must be greater than zero.');
      return;
    }
    setSaving(true);
    try {
      const updated = await updateSalaryData(candidate.id, {
        designation: form.designation.trim() || undefined,
        department: form.department.trim() || undefined,
        level: form.level.trim() || undefined,
        branch: form.branch.trim() || undefined,
        proposed_doj: form.proposed_doj.trim() || undefined,
        basic_da: toMoney(form.basic_da),
        hra: toMoney(form.hra),
        travel: toMoney(form.travel),
        hostel: toMoney(form.hostel),
        children_education: toMoney(form.children_education),
        conveyance: toMoney(form.conveyance),
        mobile: toMoney(form.mobile),
        branch_allowance: toMoney(form.branch_allowance),
        fixed_incentive: toMoney(form.fixed_incentive),
        incentive_remarks: form.incentive_remarks.trim(),
      });
      toast.success('Salary sheet updated.');
      setEditing(false);
      onUpdate(updated);
    } catch (error) {
      toast.error(extractError(error, 'Failed to update salary sheet.'));
    } finally {
      setSaving(false);
    }
  };

  const updateField = (key: keyof SalaryEditForm, value: string) => {
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  return (
    <div className="space-y-6 mt-2">
      {!isReadOnly && (
        <SalarySheetUpload candidateId={candidate.id} onDone={onUpdate} variant="banner" />
      )}

      {salaryUploaded ? (
        <>
          <div className="flex flex-wrap justify-center items-center gap-3 no-print">
            <Button
              variant="outline"
              onClick={() => handlePrint()}
              className="flex items-center gap-2 px-4 py-2 border border-slate-200 hover:bg-slate-50 text-slate-700 font-semibold text-sm rounded-sm shadow-xs transition-all duration-200"
            >
              <Printer className="w-4 h-4" /> Print Salary Proposal
            </Button>
            {canEdit && (
              <Button
                variant="secondary"
                onClick={openEditModal}
                className="flex items-center gap-2 px-4 py-2 font-semibold text-sm"
              >
                <Pencil className="w-4 h-4" /> Edit Salary
              </Button>
            )}
          </div>
          <div className="iaf-screen-wrap">
            <div ref={printRef} className="w-[210mm] mx-auto">
              <SalaryProposalSheetDocument candidate={candidate} />
            </div>
          </div>
        </>
      ) : (
        <div className="rounded-xl border border-dashed border-border bg-surface p-10 text-center text-sm text-muted-foreground">
          <FileSpreadsheet className="mx-auto mb-3 h-8 w-8 text-muted-foreground/50" />
          {isReadOnly
            ? 'Waiting for Head Office HR to upload the salary setting sheet.'
            : 'Upload the salary setting sheet above to generate the salary proposal.'}
        </div>
      )}

      <Modal
        isOpen={editing}
        onClose={() => !saving && setEditing(false)}
        title="Edit salary sheet"
        description="Updates the stored salary sheet and recalculates totals for this candidate."
        size="lg"
      >
        <div className="p-5 space-y-5 max-h-[80vh] overflow-y-auto">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground mb-2.5">Role & Joining</p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Designation</span>
                <Input value={form.designation} onChange={(e) => updateField('designation', e.target.value)} className="mt-1" />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Department</span>
                <Input value={form.department} onChange={(e) => updateField('department', e.target.value)} className="mt-1" />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Level</span>
                <Input value={form.level} onChange={(e) => updateField('level', e.target.value)} className="mt-1" />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Branch</span>
                <Input value={form.branch} onChange={(e) => updateField('branch', e.target.value)} className="mt-1" />
              </label>
              <label className="block sm:col-span-2">
                <span className="text-xs font-medium text-muted-foreground">Proposed Date of Joining</span>
                <Input type="date" value={form.proposed_doj} onChange={(e) => updateField('proposed_doj', e.target.value)} className="mt-1" />
              </label>
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-2.5">
              <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Salary Components (Monthly ₹)</p>
              <span className="text-xs font-semibold text-foreground">Total Salary: ₹{Math.round(totalSalary).toLocaleString('en-IN')}</span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Basic + DA</span>
                <Input type="number" min={0} value={form.basic_da} onChange={(e) => updateField('basic_da', e.target.value)} className="mt-1" />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">HRA</span>
                <Input type="number" min={0} value={form.hra} onChange={(e) => updateField('hra', e.target.value)} className="mt-1" />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Travel</span>
                <Input type="number" min={0} value={form.travel} onChange={(e) => updateField('travel', e.target.value)} className="mt-1" />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Hostel</span>
                <Input type="number" min={0} value={form.hostel} onChange={(e) => updateField('hostel', e.target.value)} className="mt-1" />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Children Education</span>
                <Input type="number" min={0} value={form.children_education} onChange={(e) => updateField('children_education', e.target.value)} className="mt-1" />
              </label>
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-2.5">
              <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Allowances & Incentives (Monthly ₹)</p>
              <span className="text-xs font-semibold text-foreground">Total Allowance: ₹{Math.round(totalAllowance).toLocaleString('en-IN')}</span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Conveyance / Perf.</span>
                <Input type="number" min={0} value={form.conveyance} onChange={(e) => updateField('conveyance', e.target.value)} className="mt-1" />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Mobile</span>
                <Input type="number" min={0} value={form.mobile} onChange={(e) => updateField('mobile', e.target.value)} className="mt-1" />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Branch Allowance</span>
                <Input type="number" min={0} value={form.branch_allowance} onChange={(e) => updateField('branch_allowance', e.target.value)} className="mt-1" />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted-foreground">Fixed Incentive</span>
                <Input type="number" min={0} value={form.fixed_incentive} onChange={(e) => updateField('fixed_incentive', e.target.value)} className="mt-1" />
              </label>
              <label className="block col-span-2">
                <span className="text-xs font-medium text-muted-foreground">Incentive Remarks</span>
                <Input value={form.incentive_remarks} onChange={(e) => updateField('incentive_remarks', e.target.value)} className="mt-1" placeholder="Optional" />
              </label>
            </div>
          </div>

          <div className="rounded-lg border border-border bg-muted/40 px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-muted-foreground">
              Monthly Gross Salary ({Math.round(totalSalary).toLocaleString('en-IN')} + {Math.round(totalAllowance).toLocaleString('en-IN')} + {Math.round(totalIncentive).toLocaleString('en-IN')})
            </span>
            <span className="text-sm font-bold text-foreground">₹{Math.round(grossSalary).toLocaleString('en-IN')} / month</span>
          </div>

          <div className="flex justify-end gap-2 border-t border-border pt-4">
            <Button variant="secondary" onClick={() => setEditing(false)} disabled={saving}>Cancel</Button>
            <Button onClick={() => void handleSaveSalary()} isLoading={saving}>Save Salary Changes</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
