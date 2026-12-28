import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, Clock, Printer, Save, MessageSquareText, Download } from 'lucide-react';
import { toast } from 'sonner';
import type { Candidate, Evaluation } from '../../types';
import {
  downloadAndSaveCandidatePdf,
  submitApproverDecision,
} from '../../api/candidates';
import { usePrint } from '../../hooks/usePrint';
import { Button } from '../ui';
import { HoReviewPacket } from './HoReviewPacket';
import { extractError, cn } from '../../lib/utils';
import { formatDateDmy } from '../../lib/dateTime';

interface ApproverCandidateViewProps {
  candidate: Candidate;
  evaluations: Evaluation[];
  onUpdate: (updated?: Candidate) => void;
}

export function ApproverCandidateView({ candidate, evaluations, onUpdate }: ApproverCandidateViewProps) {
  const [notes, setNotes] = useState(candidate.approver_notes ?? '');
  const [submitting, setSubmitting] = useState<'APPROVE' | 'SAVE_NOTES' | null>(null);
  const [downloadingDoc, setDownloadingDoc] = useState<'css' | 'app' | null>(null);
  const lastSyncedCandidateId = useRef(candidate.id);
  const lastSyncedNotes = useRef(candidate.approver_notes ?? '');

  useEffect(() => {
    const incoming = candidate.approver_notes ?? '';
    if (lastSyncedCandidateId.current !== candidate.id || lastSyncedNotes.current !== incoming) {
      lastSyncedCandidateId.current = candidate.id;
      lastSyncedNotes.current = incoming;
      setNotes(incoming);
    }
  }, [candidate.id, candidate.approver_notes]);

  const printRef = useRef<HTMLDivElement>(null);
  const handlePrint = usePrint({
    contentRef: printRef,
    documentTitle: `Candidate_Dossier_${candidate.full_name.replace(/\s+/g, '_')}`,
    pageStyle: `@page { size: A4 portrait; margin: 0; } html, body { margin: 0; padding: 0; background: white; -webkit-print-color-adjust: exact; print-color-adjust: exact; } .iaf-page-wrap { height: auto !important; max-height: none !important; overflow: visible !important; page-break-after: always !important; break-after: page !important; page-break-inside: auto !important; break-inside: auto !important; } .css-sheet, .iaf-sheet, .iaf-page { width: 210mm !important; min-height: 297mm !important; height: auto !important; max-height: none !important; overflow: visible !important; box-sizing: border-box !important; margin: 0 !important; padding: 12mm 12mm !important; box-shadow: none !important; border: none !important; }`,
  });

  const isApproved = candidate.approver_status === 'APPROVED';

  const handleAction = async (action: 'APPROVE' | 'SAVE_NOTES') => {
    setSubmitting(action);
    try {
      const updated = await submitApproverDecision(candidate.id, {
        action,
        interview_notes: notes,
      });
      if (action === 'APPROVE') {
        const emailFailed = (updated.profile?.raw_data?.approver_review as Record<string, unknown> | undefined)?.approvalEmailStatus === 'FAILED';
        if (emailFailed) {
          toast.warning('Candidate approved, but the email notice to Head Office HR failed.');
        } else {
          toast.success('Candidate approved and Head Office HR notified.');
        }
      } else {
        toast.success('Interview notes saved.');
      }
      onUpdate(updated);
    } catch (err: unknown) {
      toast.error(extractError(err, action === 'APPROVE' ? 'Failed to approve candidate' : 'Failed to save notes'));
    } finally {
      setSubmitting(null);
    }
  };

  return (
    <div className="space-y-6">
      <section
        className={cn(
          'rounded-xl border p-5 shadow-xs transition-colors',
          isApproved ? 'border-emerald-200 bg-emerald-50/50' : 'border-amber-200 bg-amber-50/40',
        )}
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              {isApproved ? (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-300 bg-emerald-100 px-3 py-1 text-xs font-bold text-emerald-800">
                  <CheckCircle2 className="w-4 h-4" />
                  Approved Candidate
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-300 bg-amber-100 px-3 py-1 text-xs font-bold text-amber-900">
                  <Clock className="w-4 h-4" />
                  Waiting for Your Approval
                </span>
              )}
              {candidate.approver_sent_at && (
                <span className="text-xs text-slate-600 font-medium">
                  Sent on {formatDateDmy(candidate.approver_sent_at)}
                </span>
              )}
              {isApproved && candidate.approver_approved_at && (
                <span className="text-xs text-emerald-800 font-medium">
                  Approved on {formatDateDmy(candidate.approver_approved_at)}
                </span>
              )}
            </div>
            <p className="text-xs text-slate-600">
              Review the candidate&apos;s Application Form, Resume, Technical Test results, and CSS below, enter your interview notes, and click Approve Candidate.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={downloadingDoc !== null}
              isLoading={downloadingDoc === 'css'}
              onClick={async () => {
                setDownloadingDoc('css');
                try {
                  await downloadAndSaveCandidatePdf(candidate, 'css');
                } catch (err: unknown) {
                  toast.error(extractError(err, 'Failed to download CSS'));
                } finally {
                  setDownloadingDoc(null);
                }
              }}
              className="gap-1.5 bg-white shrink-0"
            >
              <Download className="w-4 h-4" />
              Download CSS
            </Button>

            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={downloadingDoc !== null}
              isLoading={downloadingDoc === 'app'}
              onClick={async () => {
                setDownloadingDoc('app');
                try {
                  await downloadAndSaveCandidatePdf(candidate, 'application');
                } catch (err: unknown) {
                  toast.error(extractError(err, 'Failed to download Application Form'));
                } finally {
                  setDownloadingDoc(null);
                }
              }}
              className="gap-1.5 bg-white shrink-0"
            >
              <Download className="w-4 h-4" />
              Download Application
            </Button>

            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => handlePrint()}
              className="gap-1.5 bg-white shrink-0"
            >
              <Printer className="w-4 h-4" />
              Print Dossier
            </Button>
          </div>
        </div>

        <div className="space-y-3">
          <label
            htmlFor="approver-interview-notes"
            className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-700"
          >
            <MessageSquareText className="w-3.5 h-3.5" />
            Interview Box / Evaluation Notes
          </label>
          <textarea
            id="approver-interview-notes"
            rows={4}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Type your interview observations, comments, or recommendations here..."
            className="w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20"
          />

          <div className="flex flex-wrap items-center justify-end gap-2.5 pt-1">
            <Button
              type="button"
              variant="secondary"
              onClick={() => void handleAction('SAVE_NOTES')}
              disabled={submitting !== null}
              isLoading={submitting === 'SAVE_NOTES'}
              className="gap-1.5 bg-white"
            >
              <Save className="w-4 h-4" />
              Save Notes
            </Button>

            <Button
              type="button"
              variant="primary"
              onClick={() => void handleAction('APPROVE')}
              disabled={submitting !== null}
              isLoading={submitting === 'APPROVE'}
              className="gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white border-0 shadow-sm font-bold"
            >
              <CheckCircle2 className="w-4 h-4" />
              {isApproved ? 'Update Notes & Approval' : 'Approve Candidate'}
            </Button>
          </div>
        </div>
      </section>

      <div className="iaf-screen-wrap">
        <div ref={printRef} className="w-[210mm] mx-auto">
          <HoReviewPacket
            candidate={candidate}
            evaluations={evaluations}
            includeCss={true}
            includeSalaryProposal={false}
          />
        </div>
      </div>
    </div>
  );
}
