import { AlertCircle, CheckCircle2, RefreshCw } from 'lucide-react';
import { toast } from 'sonner';
import type { Candidate } from '../../types';
import { resendHeadOfficeForwardingEmail } from '../../api/candidates';
import { extractError } from '../../lib/utils';
import { Button } from '../ui';
import { formatDateTime } from '../../lib/dateTime';
import { useState } from 'react';

interface HeadOfficeForwardingEmailStatusProps {
  candidate: Candidate;
  onUpdate?: () => void;
}

export function HeadOfficeForwardingEmailStatus({ candidate, onUpdate }: HeadOfficeForwardingEmailStatusProps) {
  const [resending, setResending] = useState(false);
  const raw = candidate.profile?.raw_data;
  const status = String(raw?.headOfficeForwardingEmailStatus || '');
  const error = String(raw?.headOfficeForwardingEmailError || '');
  const sentAt = String(raw?.headOfficeForwardingEmailSentAt || '');
  const sentLabel = sentAt ? formatDateTime(sentAt) : '';
  const sent = status === 'SENT';

  const resend = async () => {
    setResending(true);
    try {
      await resendHeadOfficeForwardingEmail(candidate.id);
      toast.success('Head Office forwarding email sent again.');
      onUpdate?.();
    } catch (err) {
      toast.error(extractError(err, 'Could not send the Head Office forwarding email.'));
      onUpdate?.();
    } finally {
      setResending(false);
    }
  };

  return (
    <div
      className={`mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border px-3.5 py-2.5 text-xs ${
        sent ? 'border-emerald-200/80 bg-emerald-50/50 text-emerald-900' : 'border-rose-200 bg-rose-50/60 text-rose-900'
      }`}
      aria-labelledby="head-office-forwarding-email-title"
    >
      <div className="flex min-w-0 items-center gap-2">
        {sent ? (
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
        ) : (
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-600" />
        )}
        <p id="head-office-forwarding-email-title" className="min-w-0">
          <span className="font-semibold">
            {sent ? 'Forwarding email sent' : 'Forwarding email not sent'}
          </span>
          <span className="text-slate-600">
            {sent
              ? ` · ${candidate.email || 'no email'}${sentLabel ? ` (${sentLabel})` : ''}`
              : ` · ${error || (!candidate.email ? 'Add candidate email first.' : 'Could not send.')}`}
          </span>
        </p>
      </div>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        onClick={() => void resend()}
        isLoading={resending}
        disabled={!candidate.email}
        className="h-7 shrink-0 px-2.5 text-xs font-semibold text-slate-700 hover:bg-white/80"
      >
        <RefreshCw className="mr-1.5 h-3 w-3" />
        {sent ? 'Send again' : 'Resend'}
      </Button>
    </div>
  );
}
