import { useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft,
  BadgeCheck,
  Camera,
  Check,
  CheckCheck,
  Copy,
  Mail,
  MessageCircle,
  MoreVertical,
  Paperclip,
  Phone,
  Send,
  Smile,
  Video,
  Wifi,
} from 'lucide-react';
import { toast } from 'sonner';

import type { Candidate, Evaluation, InterviewMode } from '../../types';
import { scheduleEvaluation, sendEvaluationEmailInvite, sendEvaluationWhatsAppInvite } from '../../api/evaluations';
import { updateCandidateStage } from '../../api/candidates';
import { Button, Input, Select } from '../ui';
import { WhatsAppSendChoices } from './WhatsAppSendChoices';
import {
  NIPPON_HO_MEETING_POINT,
  buildHeadOfficeInterviewWhatsAppMessage,
  isWhatsAppUrl,
  openWhatsAppChat,
  splitMessageLinks,
  type OnlineInterviewChannel,
} from '../../lib/whatsappTemplate';
import { copyTextToClipboard, extractError } from '../../lib/utils';
import { formatDate, formatTime } from '../../lib/dateTime';
import { useAuth } from '../../auth';
import { riverLogo, toyotaHrProfile } from '../../assets';

interface HeadOfficeInvitePanelProps {
  candidate: Candidate;
  evaluation: Evaluation;
  onUpdate: (opts?: { candidate?: boolean }) => void;
  onSent?: () => void;
  isReadOnly?: boolean;
}

const WHATSAPP_WALLPAPER_SVG = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='64' height='64' viewBox='0 0 64 64'%3E%3Cg fill='none' stroke='%23cbbba4' stroke-width='1.1' stroke-opacity='0.32'%3E%3Ccircle cx='14' cy='14' r='4'/%3E%3Cpath d='M44 10l6 4-4 6-6-4z'/%3E%3Cpath d='M12 46c3-3 7-3 10 0'/%3E%3Ccircle cx='48' cy='46' r='3'/%3E%3Cpath d='M30 28l4 4m0-4l-4 4'/%3E%3C/g%3E%3C/svg%3E")`;

function renderWhatsAppFormatting(text: string) {
  return splitMessageLinks(text).map((segment, segIdx) => {
    if (isWhatsAppUrl(segment)) {
      return (
        <a
          key={`url-${segIdx}`}
          href={segment}
          target="_blank"
          rel="noopener noreferrer"
          className="text-[#027eb5] underline underline-offset-2 break-all hover:text-[#026aa3]"
        >
          {segment}
        </a>
      );
    }
    const parts = segment.split(/\*(.*?)\*/g);
    return (
      <span key={`txt-${segIdx}`}>
        {parts.map((part, index) =>
          index % 2 === 1 ? (
            <strong key={index} className="font-semibold text-[#111b21]">
              {part}
            </strong>
          ) : (
            <span key={index}>{part}</span>
          )
        )}
      </span>
    );
  });
}

function localDateTimeValue(value?: string | null) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const offset = date.getTimezoneOffset() * 60000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 16);
}

function toIso(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

function parseOnlineSchedule(
  mode: InterviewMode | null | undefined,
  locationOrLink: string | null | undefined,
): { platform: OnlineInterviewChannel | ''; link: string } {
  if (mode !== 'ONLINE') return { platform: '', link: '' };
  const raw = (locationOrLink || '').trim();
  if (!raw) return { platform: '', link: '' };
  if (raw.toLowerCase() === 'telephonic') return { platform: 'TELEPHONIC', link: '' };
  if (raw.toLowerCase() === 'whatsapp video call') return { platform: 'WHATSAPP_VIDEO', link: '' };
  if (raw.toLowerCase() === 'google meet') return { platform: 'GOOGLE_MEET', link: '' };
  return { platform: 'GOOGLE_MEET', link: raw };
}

export function HeadOfficeInvitePanel({ candidate, evaluation, onUpdate, onSent, isReadOnly = false }: HeadOfficeInvitePanelProps) {
  const { user } = useAuth();
  const defaultOfficeAddress = candidate.brand === 'RIVER' ? 'River Head Office' : NIPPON_HO_MEETING_POINT;
  const initialOnline = parseOnlineSchedule(evaluation.interview_mode, evaluation.location_or_link);
  const [scheduledTime, setScheduledTime] = useState(() => localDateTimeValue(evaluation.scheduled_time));
  const [mode, setMode] = useState<InterviewMode | ''>(evaluation.interview_mode || '');
  const [onlinePlatform, setOnlinePlatform] = useState<OnlineInterviewChannel | ''>(initialOnline.platform);
  const [location, setLocation] = useState(() =>
    evaluation.interview_mode !== 'ONLINE' && evaluation.location_or_link
      ? evaluation.location_or_link
      : defaultOfficeAddress
  );
  const [meetingLink, setMeetingLink] = useState(() => initialOnline.link);
  const [saving, setSaving] = useState(false);
  const [sending, setSending] = useState(false);
  const [sendingEmail, setSendingEmail] = useState(false);
  const [whatsAppOpened, setWhatsAppOpened] = useState(false);
  const [confirmingWhatsApp, setConfirmingWhatsApp] = useState(false);
  const [copiedMessage, setCopiedMessage] = useState(false);
  const isHOUser = user?.role === 'HO_HR';
  const evaluationScheduledTime = evaluation.scheduled_time;
  const evaluationMode = evaluation.interview_mode;
  const evaluationLocation = evaluation.location_or_link;
  const isOnline = mode === 'ONLINE';

  useEffect(() => {
    setScheduledTime(localDateTimeValue(evaluationScheduledTime));
    setMode(evaluationMode || '');
    const parsedOnline = parseOnlineSchedule(evaluationMode, evaluationLocation);
    if (evaluationMode === 'ONLINE') {
      setOnlinePlatform(parsedOnline.platform);
      setMeetingLink(parsedOnline.link);
      setLocation(defaultOfficeAddress);
    } else {
      setLocation(evaluationLocation || defaultOfficeAddress);
      setOnlinePlatform('');
      setMeetingLink('');
    }
  }, [evaluation.id, evaluation.updated_at, evaluationScheduledTime, evaluationMode, evaluationLocation, defaultOfficeAddress]);

  const savedOnline = parseOnlineSchedule(evaluationMode, evaluationLocation);
  const targetLocationOrLink = isOnline
    ? onlinePlatform === 'TELEPHONIC'
      ? 'Telephonic'
      : onlinePlatform === 'WHATSAPP_VIDEO'
        ? 'WhatsApp Video Call'
        : onlinePlatform === 'GOOGLE_MEET'
          ? meetingLink.trim() || 'Google Meet'
          : ''
    : location.trim();
  const isScheduleValid = Boolean(
    scheduledTime &&
    mode &&
    (isOnline ? Boolean(onlinePlatform) : Boolean(location.trim()))
  );
  const isValid = Boolean(candidate.phone && isScheduleValid);
  const isSaved =
    scheduledTime === localDateTimeValue(evaluationScheduledTime) &&
    mode === (evaluationMode || '') &&
    (!isOnline || onlinePlatform === savedOnline.platform) &&
    targetLocationOrLink === (evaluationLocation || '').trim();
  const schedule = scheduledTime ? new Date(scheduledTime) : null;
  const dateLabel = schedule && !Number.isNaN(schedule.getTime()) ? formatDate(schedule) : 'Date not set';
  const timeLabel = schedule && !Number.isNaN(schedule.getTime()) ? formatTime(schedule) : 'Time not set';
  const modeLabel = mode === 'PHYSICAL' ? 'Walk-in' : mode === 'ONLINE' ? 'Online' : 'Mode not set';
  const message = useMemo(
    () => buildHeadOfficeInterviewWhatsAppMessage({
      candidateName: candidate.full_name,
      position: candidate.position_applied_for || candidate.department || 'the role',
      date: dateLabel,
      time: timeLabel,
      mode: modeLabel,
      onlinePlatform: isOnline ? onlinePlatform : '',
      locationOrLink: isOnline
        ? onlinePlatform === 'TELEPHONIC'
          ? 'Telephonic'
          : onlinePlatform === 'WHATSAPP_VIDEO'
            ? 'WhatsApp Video Call'
            : meetingLink.trim() || 'Google Meet'
        : location.trim() || 'Location or link not set',
      recruiterName: user?.full_name || 'Head Office HR',
      brand: candidate.brand,
    }),
    [candidate.full_name, candidate.position_applied_for, candidate.department, candidate.brand, dateLabel, timeLabel, modeLabel, isOnline, onlinePlatform, meetingLink, location, user?.full_name]
  );

  const saveSchedule = async () => {
    const iso = toIso(scheduledTime);
    if (!candidate.phone && !candidate.email) {
      toast.error('Candidate phone number or email is required');
      return false;
    }
    if (!iso || !mode || (isOnline ? !onlinePlatform : !location.trim())) {
      toast.error(isOnline
        ? 'Select date, time, and Google Meet, Telephonic, or WhatsApp Video Call first'
        : 'Set the interview date, time, mode, and Head Office location first');
      return false;
    }
    setSaving(true);
    try {
      await scheduleEvaluation(evaluation.id, {
        interview_mode: mode,
        scheduled_time: iso,
        location_or_link: targetLocationOrLink,
      });
      toast.success('Head Office interview schedule saved');
      onUpdate({ candidate: true });
      return true;
    } catch (err) {
      toast.error(extractError(err, 'Failed to save interview schedule'));
      return false;
    } finally {
      setSaving(false);
    }
  };

  const sendViaDoubleTick = async () => {
    if (!isValid || !isSaved || sending) return;
    setSending(true);
    try {
      const variables: Record<string, string> = {
        candidateName: candidate.full_name,
        position: candidate.position_applied_for || candidate.department || 'the role',
        date: dateLabel,
        time: timeLabel,
        mode: isOnline
          ? (onlinePlatform === 'TELEPHONIC'
              ? 'Online (Telephonic)'
              : onlinePlatform === 'WHATSAPP_VIDEO'
                ? 'Online (WhatsApp Video Call)'
                : 'Online (Google Meet)')
          : modeLabel,
        recruiterName: user?.full_name || 'Head Office HR',
        brand: candidate.brand,
      };
      if (!isOnline) variables.locationOrLink = location.trim();
      await sendEvaluationWhatsAppInvite(evaluation.id, {
        to_phone: candidate.phone,
        recipient_type: 'CANDIDATE',
        variables,
      });
      await markInvitationSent('DoubleTick');
    } catch (err) {
      toast.error(extractError(err, 'Failed to send Head Office invitation'));
    } finally {
      setSending(false);
    }
  };

  const markInvitationSent = async (method: string) => {
    await updateCandidateStage(candidate.id, 'HO_INTERVIEWS', `Head Office interview invitation sent via ${method}.`);
    toast.success('Head Office invitation recorded; candidate moved to Interviews');
    onUpdate({ candidate: true });
    onSent?.();
  };

  const sendViaEmail = async () => {
    if (!candidate.email) {
      toast.error('Candidate email address is missing');
      return;
    }
    if (!isScheduleValid || !isSaved || sendingEmail) return;
    setSendingEmail(true);
    try {
      await sendEvaluationEmailInvite(evaluation.id);
      await markInvitationSent('Email');
    } catch (err) {
      toast.error(extractError(err, 'Failed to send Head Office invitation email'));
    } finally {
      setSendingEmail(false);
    }
  };

  const openDirectWhatsApp = () => {
    if (!isValid || !isSaved) return;
    const opened = openWhatsAppChat(candidate.phone, message);
    if (!opened) {
      toast.error('WhatsApp did not open. Allow pop-ups, then try again.');
      return;
    }
    toast.success('Opened WhatsApp with the invitation ready to send');
    setWhatsAppOpened(true);
  };

  const confirmWhatsAppSent = async () => {
    setConfirmingWhatsApp(true);
    try {
      await markInvitationSent('WhatsApp');
      setWhatsAppOpened(false);
    } catch (err) {
      toast.error(extractError(err, 'Failed to record that the WhatsApp invitation was sent'));
    } finally {
      setConfirmingWhatsApp(false);
    }
  };

  const copyMessage = async () => {
    const ok = await copyTextToClipboard(message);
    if (ok) {
      setCopiedMessage(true);
      setTimeout(() => setCopiedMessage(false), 2000);
      toast.success('WhatsApp message copied');
    } else {
      toast.error('Failed to copy WhatsApp message');
    }
  };

  return (
    <section className="mt-4 rounded-xl border border-slate-200/80 bg-white p-5">
      <div className="grid items-center gap-6 lg:grid-cols-[minmax(0,1fr)_280px]">
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-2 text-base font-bold text-slate-900">
              <Send className="h-4 w-4 text-primary" />
              Head Office interview invitation
            </h3>
            {isSaved && (isValid || (isHOUser && isScheduleValid && Boolean(candidate.email))) && (
              <span className="inline-flex items-center rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">
                Ready to send
              </span>
            )}
          </div>
          <div className="grid gap-3.5 sm:grid-cols-2">
            <label className="block space-y-1.5 text-xs font-semibold text-slate-700">
              <span>Date &amp; time</span>
              <Input
                type="datetime-local"
                value={scheduledTime}
                disabled={isReadOnly || saving}
                onChange={(e) => setScheduledTime(e.target.value)}
                className="h-10 bg-white text-sm"
              />
            </label>
            <label className="block space-y-1.5 text-xs font-semibold text-slate-700">
              <span>Interview mode</span>
              <Select
                value={mode}
                disabled={isReadOnly || saving}
                onChange={(e) => setMode(e.target.value as InterviewMode)}
                className="min-h-10 h-10 bg-white text-sm"
              >
                <option value="">Select mode</option>
                <option value="PHYSICAL">Walk-in at Head Office</option>
                <option value="ONLINE">Online</option>
              </Select>
            </label>
          </div>

          {isOnline ? (
            <div className="space-y-3 rounded-xl border border-slate-200/90 bg-slate-50/70 p-3.5">
              <div className="space-y-1.5">
                <span className="block text-xs font-semibold text-slate-700">
                  Online interview option <span className="text-danger">*</span>
                </span>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3" role="group" aria-label="Online interview option">
                  <button
                    type="button"
                    disabled={isReadOnly || saving}
                    aria-pressed={onlinePlatform === 'GOOGLE_MEET'}
                    onClick={() => setOnlinePlatform('GOOGLE_MEET')}
                    className={`flex items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs font-semibold transition-all cursor-pointer disabled:opacity-60 ${
                      onlinePlatform === 'GOOGLE_MEET'
                        ? 'border-sky-500 bg-sky-50 text-sky-800 shadow-2xs ring-1 ring-sky-500/20'
                        : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:text-slate-900'
                    }`}
                  >
                    <Video className="h-3.5 w-3.5 shrink-0" />
                    <span>Google Meet</span>
                  </button>
                  <button
                    type="button"
                    disabled={isReadOnly || saving}
                    aria-pressed={onlinePlatform === 'TELEPHONIC'}
                    onClick={() => setOnlinePlatform('TELEPHONIC')}
                    className={`flex items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs font-semibold transition-all cursor-pointer disabled:opacity-60 ${
                      onlinePlatform === 'TELEPHONIC'
                        ? 'border-emerald-500 bg-emerald-50 text-emerald-800 shadow-2xs ring-1 ring-emerald-500/20'
                        : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:text-slate-900'
                    }`}
                  >
                    <Phone className="h-3.5 w-3.5 shrink-0" />
                    <span>Telephonic</span>
                  </button>
                  <button
                    type="button"
                    disabled={isReadOnly || saving}
                    aria-pressed={onlinePlatform === 'WHATSAPP_VIDEO'}
                    onClick={() => setOnlinePlatform('WHATSAPP_VIDEO')}
                    className={`flex items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs font-semibold transition-all cursor-pointer disabled:opacity-60 ${
                      onlinePlatform === 'WHATSAPP_VIDEO'
                        ? 'border-teal-500 bg-teal-50 text-teal-800 shadow-2xs ring-1 ring-teal-500/20'
                        : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:text-slate-900'
                    }`}
                  >
                    <MessageCircle className="h-3.5 w-3.5 shrink-0" />
                    <span>WhatsApp Video Call</span>
                  </button>
                </div>
              </div>

              {onlinePlatform === 'GOOGLE_MEET' && (
                <div className="space-y-1.5">
                  <label htmlFor="ho-interview-meeting-link" className="text-xs font-semibold text-slate-700">
                    Google Meet link <span className="font-normal text-slate-500">(optional)</span>
                  </label>
                  <Input
                    id="ho-interview-meeting-link"
                    placeholder="Paste Google Meet link (or leave blank to share later)"
                    value={meetingLink}
                    maxLength={255}
                    disabled={isReadOnly || saving}
                    onChange={(e) => setMeetingLink(e.target.value)}
                    className="h-10 bg-white text-sm placeholder:text-slate-400"
                  />
                  <p className="text-[11px] text-slate-500">
                    Pasted link appears in the WhatsApp message and candidate portal. Leave blank to show &ldquo;joining link will be shared shortly.&rdquo;
                  </p>
                </div>
              )}

              {onlinePlatform === 'TELEPHONIC' && (
                <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50/70 px-3 py-2 text-xs font-medium text-emerald-900">
                  <Phone className="h-3.5 w-3.5 shrink-0 text-emerald-700" />
                  <span>Telephonic interview selected — candidate will be asked to keep their phone available at the scheduled time.</span>
                </div>
              )}

              {onlinePlatform === 'WHATSAPP_VIDEO' && (
                <div className="flex items-center gap-2 rounded-lg border border-teal-200 bg-teal-50/70 px-3 py-2 text-xs font-medium text-teal-900">
                  <MessageCircle className="h-3.5 w-3.5 shrink-0 text-teal-700" />
                  <span>WhatsApp Video Call selected — candidate will be asked to keep WhatsApp available with a stable internet connection.</span>
                </div>
              )}

              {!onlinePlatform && (
                <p className="text-[11px] font-medium text-amber-700">
                  Choose Google Meet, Telephonic, or WhatsApp Video Call to continue.
                </p>
              )}
            </div>
          ) : (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <label htmlFor="ho-interview-location" className="text-xs font-semibold text-slate-700">
                  Head Office location
                </label>
                {!isReadOnly && location.trim() !== defaultOfficeAddress && (
                  <button
                    type="button"
                    onClick={() => setLocation(defaultOfficeAddress)}
                    className="text-[11px] font-semibold text-red-600 hover:underline cursor-pointer"
                  >
                    Reset default
                  </button>
                )}
              </div>
              <Input
                id="ho-interview-location"
                placeholder={defaultOfficeAddress}
                value={location}
                disabled={isReadOnly || saving}
                onChange={(e) => setLocation(e.target.value)}
                className="h-10 bg-white text-sm placeholder:text-slate-400"
              />
            </div>
          )}

          {!isReadOnly && (
            <div className="space-y-3 pt-1">
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  type="button"
                  onClick={() => void saveSchedule()}
                  isLoading={saving}
                  disabled={!isScheduleValid || isSaved || (!candidate.phone && !candidate.email)}
                  className="h-10 px-5 font-semibold"
                >
                  {isSaved && isScheduleValid ? 'Schedule saved' : 'Save schedule'}
                </Button>
                {!candidate.phone && (
                  <p className="text-xs font-medium text-danger" role="alert">
                    Candidate phone number missing.
                  </p>
                )}
                {isHOUser && !candidate.email && (
                  <p className="text-xs font-medium text-amber-700" role="status">
                    Candidate email missing (add email to send via Email).
                  </p>
                )}
                {!isSaved && isScheduleValid && (
                  <p className="text-xs font-medium text-amber-700" role="status">
                    Save schedule before sending.
                  </p>
                )}
              </div>

              <div className="border-t border-slate-100 pt-3 space-y-2">
                <div className="flex flex-wrap items-center gap-2 [&>div]:sm:justify-start">
                  <WhatsAppSendChoices
                    onDoubleTick={() => void sendViaDoubleTick()}
                    onOpenWhatsApp={openDirectWhatsApp}
                    doubleTickLoading={sending || confirmingWhatsApp}
                    disabled={!isValid || !isSaved || sendingEmail}
                    openWhatsAppDisabled={!candidate.phone || sendingEmail}
                  />
                  {isHOUser && (
                    <Button
                      type="button"
                      variant="secondary"
                      isLoading={sendingEmail}
                      disabled={!isScheduleValid || !isSaved || !candidate.email || sending || confirmingWhatsApp || sendingEmail}
                      onClick={() => void sendViaEmail()}
                      title={
                        candidate.email
                          ? 'Emails candidate and CCs Head Office & concerned branch HR'
                          : 'Candidate email address is missing'
                      }
                      className="gap-1.5"
                    >
                      <Mail className="h-4 w-4" />
                      Send via Email
                    </Button>
                  )}
                  <Button
                    type="button"
                    variant="outline"
                    disabled={!isScheduleValid}
                    onClick={() => void copyMessage()}
                    className="gap-1.5"
                  >
                    {copiedMessage ? <Check className="h-4 w-4 text-emerald-600" /> : <Copy className="h-4 w-4" />}
                    {copiedMessage ? 'Copied!' : 'Copy message'}
                  </Button>
                </div>
                {whatsAppOpened && (
                  <Button
                    type="button"
                    variant="secondary"
                    className="w-full sm:w-auto"
                    onClick={() => void confirmWhatsAppSent()}
                    isLoading={confirmingWhatsApp}
                  >
                    I sent this on WhatsApp
                  </Button>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Realistic smartphone WhatsApp preview (authentic ~2:1 aspect ratio, scrollable chat) */}
        <div className="mx-auto w-full max-w-[272px]">
          <div className="relative flex h-[545px] w-full flex-col overflow-hidden rounded-[40px] border-[6px] border-[#18181b] bg-[#18181b] shadow-[0_24px_48px_-12px_rgba(15,23,42,0.38),0_0_0_1px_rgba(255,255,255,0.14)_inset]">
            <div className="relative flex flex-1 flex-col overflow-hidden rounded-[34px] bg-[#efeae2]">
              {/* Top Dynamic Island + iOS status bar */}
              <div className="relative z-20 flex h-8 shrink-0 select-none items-center justify-between bg-[#075E54] px-5 pt-1.5 text-[10px] font-semibold text-white/95">
                <span className="tabular-nums">9:41</span>
                <div className="absolute left-1/2 top-2 h-[14px] w-[74px] -translate-x-1/2 rounded-full bg-[#111315] shadow-inner" />
                <div className="flex items-center gap-1.5">
                  <Wifi className="h-3 w-3" />
                  <div className="flex h-2.5 w-4 items-center rounded-[3px] border border-white/80 p-[1px]">
                    <div className="h-full w-3 rounded-[1px] bg-white" />
                  </div>
                </div>
              </div>

              {/* WhatsApp Business Header */}
              <div className="relative z-10 flex h-12 shrink-0 select-none items-center justify-between bg-[#075E54] px-2.5 text-white shadow-sm">
                <div className="flex min-w-0 items-center gap-1.5">
                  <ArrowLeft className="h-4 w-4 shrink-0 opacity-95" aria-hidden="true" />
                  <div className="h-8 w-8 shrink-0 overflow-hidden rounded-full bg-white ring-1 ring-white/25">
                    <img
                      src={candidate.brand === 'RIVER' ? riverLogo : toyotaHrProfile}
                      alt=""
                      className="h-full w-full object-cover"
                    />
                  </div>
                  <div className="min-w-0 ml-0.5">
                    <p className="flex items-center gap-1 truncate text-[12px] font-semibold leading-tight">
                      <span className="truncate">{candidate.brand === 'RIVER' ? 'River HR' : 'Nippon Toyota HR'}</span>
                      <BadgeCheck className="h-3.5 w-3.5 shrink-0 text-[#34B7F1]" aria-hidden="true" />
                    </p>
                    <p className="text-[10px] leading-tight text-white/80">Official Business Account</p>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-2 pr-1 text-white/95">
                  <Video className="h-4 w-4" aria-hidden="true" />
                  <Phone className="h-3.5 w-3.5" aria-hidden="true" />
                  <MoreVertical className="h-4 w-4" aria-hidden="true" />
                </div>
              </div>

              {/* Scrollable Chat Wallpaper Body */}
              <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-[#efeae2]">
                <div
                  className="pointer-events-none absolute inset-0"
                  style={{ backgroundImage: WHATSAPP_WALLPAPER_SVG }}
                />

                <div className="relative z-10 min-h-0 flex-1 overflow-y-auto overscroll-contain px-2.5 py-2.5 space-y-2 [&::-webkit-scrollbar]:w-1 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-black/15 [&::-webkit-scrollbar-track]:bg-transparent">
                  <div className="mx-auto w-fit select-none rounded-lg bg-[#e1f2fb] px-2.5 py-0.5 text-[9.5px] font-semibold uppercase tracking-wide text-[#54656f] shadow-2xs">
                    Today
                  </div>

                  <div className="relative ml-1.5 max-w-[92%] rounded-xl rounded-tl-none bg-white px-2.5 py-2 text-[11px] leading-[1.4] text-[#111b21] shadow-[0_1px_1px_rgba(11,20,26,0.12)]">
                    <span
                      aria-hidden="true"
                      className="absolute -left-[7px] top-0 h-0 w-0 border-r-[8px] border-t-[9px] border-r-white border-t-transparent"
                    />
                    <div className="whitespace-pre-wrap break-words pb-3.5">
                      {renderWhatsAppFormatting(message)}
                    </div>
                    <div className="absolute bottom-1 right-2 flex select-none items-center gap-0.5">
                      <span className="text-[9px] text-[#667781] tabular-nums">{formatTime(new Date())}</span>
                      <CheckCheck className="h-3.5 w-3.5 text-[#34B7F1]" strokeWidth={2.2} aria-hidden="true" />
                    </div>
                  </div>
                </div>

                {/* WhatsApp Input Bar + Home Indicator */}
                <div className="relative z-10 shrink-0 select-none px-2 pb-1.5 pt-1">
                  <div className="flex items-center gap-1.5">
                    <div className="flex h-8 flex-1 items-center gap-1.5 rounded-full bg-white px-2.5 shadow-xs">
                      <Smile className="h-4 w-4 shrink-0 text-[#8696a0]" />
                      <span className="flex-1 text-[11px] text-[#8696a0]">Message</span>
                      <Paperclip className="h-3.5 w-3.5 shrink-0 text-[#8696a0]" />
                      <Camera className="h-4 w-4 shrink-0 text-[#8696a0]" />
                    </div>
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#00a884] text-white shadow-xs">
                      <Send className="h-3.5 w-3.5" fill="currentColor" strokeWidth={0} />
                    </div>
                  </div>
                  <div className="mx-auto mt-1.5 h-1 w-24 rounded-full bg-slate-900/25" />
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
