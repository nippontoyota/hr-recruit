import { useState } from 'react';
import { CheckCircle2, Clock, RefreshCw, Send, MessageSquareText, MessageCircle } from 'lucide-react';
import { toast } from 'sonner';
import type { Candidate } from '../../types';
import { sendCandidateForApproval } from '../../api/candidates';
import { Button } from '../ui';
import { extractError, cn } from '../../lib/utils';
import { formatDateDmy } from '../../lib/dateTime';
import { formatBranchName } from '../../lib/branding';
import {
  JERRY_WHATSAPP_PHONE,
  buildApproverWhatsAppMessage,
  openWhatsAppChat,
} from '../../lib/whatsappTemplate';

interface ApproverStatusCardProps {
  candidate: Candidate;
  onUpdate: (updated?: Candidate) => void;
  isReadOnly?: boolean;
}

const APPROVAL_ELIGIBLE_STAGES = new Set([
  'CSS',
  'SALARY_DETAILS',
  'FINAL_APPROVAL',
  'OFFER_RESPONSE',
  'HIRED',
]);

export function ApproverStatusCard({ candidate, onUpdate, isReadOnly = false }: ApproverStatusCardProps) {
  const [sending, setSending] = useState(false);
  const [sendingWhatsApp, setSendingWhatsApp] = useState(false);

  const status = candidate.approver_status ?? null;
  const reviewMeta = (candidate.profile?.raw_data?.approver_review ?? {}) as Record<string, unknown>;
  const notifyFailed = reviewMeta.notifyEmailStatus === 'FAILED';
  const eligible = APPROVAL_ELIGIBLE_STAGES.has(candidate.current_stage) || status !== null;

  if (!eligible) return null;
  if (isReadOnly && !status) return null;

  const handleSend = async () => {
    setSending(true);
    try {
      const updated = await sendCandidateForApproval(candidate.id);
      const emailFailed = (updated.profile?.raw_data?.approver_review as Record<string, unknown> | undefined)?.notifyEmailStatus === 'FAILED';
      if (emailFailed) {
        toast.warning("Sent to Jerry's approval queue, but email notification could not be delivered.");
      } else {
        toast.success(status === 'PENDING' ? "Reminder sent to Jerry." : "Sent to Jerry for approval.");
      }
      onUpdate(updated);
    } catch (err: unknown) {
      toast.error(extractError(err, 'Failed to send for approval'));
    } finally {
      setSending(false);
    }
  };

  const handleSendWhatsApp = async () => {
    const message = buildApproverWhatsAppMessage({
      candidateName: candidate.full_name,
      candidateCode: candidate.candidate_id,
      position: candidate.position_applied_for,
      department: candidate.department,
      branch: formatBranchName(candidate.branch_location) || candidate.branch_location,
      link: `${window.location.origin}/candidates/${candidate.id}`,
    });
    const opened = openWhatsAppChat(JERRY_WHATSAPP_PHONE, message);
    if (!opened) {
      toast.warning('Pop-up blocked — please allow pop-ups to open WhatsApp.');
    }

    setSendingWhatsApp(true);
    try {
      const updated = await sendCandidateForApproval(candidate.id, {
        sendEmail: false,
        channel: 'WHATSAPP',
      });
      toast.success("WhatsApp opened & candidate queued for Jerry's approval.");
      onUpdate(updated);
    } catch (err: unknown) {
      toast.error(extractError(err, 'Failed to queue candidate for Jerry'));
    } finally {
      setSendingWhatsApp(false);
    }
  };

  return (
    <div
      className={cn(
        'mb-4 rounded-xl border px-4 py-3.5 transition-colors',
        status === 'APPROVED'
          ? 'border-emerald-200 bg-emerald-50/70'
          : status === 'PENDING'
            ? 'border-amber-200 bg-amber-50/70'
            : 'border-slate-200 bg-slate-50/70',
      )}
    >
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            {status === 'APPROVED' ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-300 bg-emerald-100 px-2.5 py-0.5 text-xs font-bold text-emerald-800">
                <CheckCircle2 className="w-3.5 h-3.5" />
                Approved by {candidate.approver_reviewed_by || 'Jerry'}
              </span>
            ) : status === 'PENDING' ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-300 bg-amber-100 px-2.5 py-0.5 text-xs font-bold text-amber-900">
                <Clock className="w-3.5 h-3.5" />
                Waiting for Jerry&apos;s Approval
              </span>
            ) : (
              <span className="text-xs font-bold uppercase tracking-wider text-slate-700">
                Optional Approval Add-on (Jerry)
              </span>
            )}

            {status === 'PENDING' && candidate.approver_sent_at && (
              <span className="text-xs text-amber-800/80 font-medium">
                Sent on {formatDateDmy(candidate.approver_sent_at)}
              </span>
            )}
            {status === 'APPROVED' && candidate.approver_approved_at && (
              <span className="text-xs text-emerald-800/80 font-medium">
                Approved on {formatDateDmy(candidate.approver_approved_at)}
              </span>
            )}
          </div>

          <p className="text-xs text-slate-600">
            {status === 'APPROVED'
              ? 'Final approval recorded. You can proceed freely with Salary Sheet & Offer Letter.'
              : status === 'PENDING'
                ? 'This approval is optional and non-blocking — you can still prepare Salary Sheet & Offer Letter anytime.'
                : 'Send the Application, Resume, Technical Test & CSS packet to Jerry for review (non-blocking).'}
          </p>

          {notifyFailed && status === 'PENDING' && (
            <p className="text-xs font-medium text-rose-700">
              Email notification failed ({String(reviewMeta.notifyEmailError || 'SMTP error')}), though the candidate is visible in Jerry&apos;s portal queue.
            </p>
          )}
        </div>

        {!isReadOnly && status !== 'APPROVED' && (
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Button
              type="button"
              size="sm"
              variant={status === 'PENDING' ? 'secondary' : 'primary'}
              onClick={handleSend}
              isLoading={sending}
              disabled={sending || sendingWhatsApp}
              className={cn(
                'gap-1.5 text-xs font-semibold',
                status === 'PENDING' && 'border-amber-300 bg-white text-amber-900 hover:bg-amber-100/70',
              )}
            >
              {status === 'PENDING' ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5" />
                  Resend Email Reminder
                </>
              ) : (
                <>
                  <Send className="w-3.5 h-3.5" />
                  Send for Jerry&apos;s Approval
                </>
              )}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="primary"
              onClick={handleSendWhatsApp}
              isLoading={sendingWhatsApp}
              disabled={sending || sendingWhatsApp}
              className="gap-1.5 text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white border-emerald-700"
            >
              <MessageCircle className="w-3.5 h-3.5" />
              Send via WhatsApp
            </Button>
          </div>
        )}
      </div>

      {candidate.approver_notes && (
        <div className="mt-3 rounded-lg border border-black/10 bg-white/90 px-3 py-2.5">
          <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-500 mb-1">
            <MessageSquareText className="w-3.5 h-3.5" />
            Jerry&apos;s Interview Notes
          </div>
          <p className="text-sm text-slate-800 whitespace-pre-wrap">{candidate.approver_notes}</p>
        </div>
      )}
    </div>
  );
}
