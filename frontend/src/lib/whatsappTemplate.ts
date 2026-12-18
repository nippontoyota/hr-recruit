import { formatDate, formatTime } from './dateTime';
import { getBrandConfig } from './branding';

export type OnlineInterviewChannel = 'GOOGLE_MEET' | 'TELEPHONIC' | 'WHATSAPP_VIDEO';

export interface WhatsAppTemplateVars {
  brand?: string | null;
  candidateName: string;
  position: string;
  formLink: string;
  branchName: string;
  visitDate: string;
  arrivalTime: string;
  mapsLink: string;
  recruiterName: string;
  extraInstructions: string;
  /** Structured Meeting Point / Touch Point fields, saved per branch. When both
   * meetingPoint and touchPoint1 are set, these drive the message instead of the
   * freeform extraInstructions text (which is kept for older saved drafts). */
  meetingPoint: string;
  touchPoint1: string;
  touchPoint2: string;
  mode?: 'IN_PERSON' | 'ONLINE';
  onlinePlatform?: OnlineInterviewChannel;
  meetingLink?: string;
}

const DEFAULT_EXTRA =
  'Meeting Point – Floor 3rd – Sales Training Room / HR Department\nTouch Point 1 – Sreehari (HRD) 8606986060\nTouch Point 2 – Mathew (HRD) 9544286099';
const DEFAULT_RIVER_EXTRA =
  'Meeting Point – River HR desk\nTouch Point 1 – River Talent Acquisition';

/** Builds the Meeting Point / Touch Point block from structured fields, falling
 * back to freeform extraInstructions (or the hardcoded default) when unset. */
export function composeExtraInstructions(vars: Pick<WhatsAppTemplateVars, 'brand' | 'meetingPoint' | 'touchPoint1' | 'touchPoint2' | 'extraInstructions'>): string {
  const meetingPoint = vars.meetingPoint.trim();
  const touchPoint1 = vars.touchPoint1.trim();
  const touchPoint2 = vars.touchPoint2.trim();
  if (meetingPoint && touchPoint1) {
    const lines = [`Meeting Point – ${meetingPoint}`, `Touch Point 1 – ${touchPoint1}`];
    if (touchPoint2) lines.push(`Touch Point 2 – ${touchPoint2}`);
    return lines.join('\n');
  }
  return vars.extraInstructions.trim() || (getBrandConfig(vars.brand).key === 'RIVER' ? DEFAULT_RIVER_EXTRA : DEFAULT_EXTRA);
}

const UNSET_POSITIONS = new Set(['', 'unknown', 'unknown position', 'the applied']);

export function sanitizeWhatsAppPosition(value?: string | null): string {
  const text = (value || '').trim();
  if (!text || UNSET_POSITIONS.has(text.toLowerCase())) return '';
  return text;
}

export function consideringForLabel(department?: string | null, experience?: string | null): string {
  return [department?.trim(), experience?.trim()].filter(Boolean).join(' - ');
}

/** Real role, else considering-for. Never "Unknown". */
export function positionForWhatsApp(input: {
  positionAppliedFor?: string | null;
  department?: string | null;
  experience?: string | null;
}): string {
  const role = sanitizeWhatsAppPosition(input.positionAppliedFor);
  if (role) return role;
  return '';
}

export function buildWhatsAppMessage(vars: WhatsAppTemplateVars): string {
  const brand = getBrandConfig(vars.brand);
  const dateLabel = vars.visitDate.trim() || '(select visit date)';
  const positionLabel = sanitizeWhatsAppPosition(vars.position) || '(select position)';
  const isOnline = vars.mode === 'ONLINE';

  if (isOnline) {
    const channel: OnlineInterviewChannel =
      vars.onlinePlatform === 'TELEPHONIC' || vars.onlinePlatform === 'WHATSAPP_VIDEO'
        ? vars.onlinePlatform
        : 'GOOGLE_MEET';
    const isTelephonic = channel === 'TELEPHONIC';
    const isWhatsAppVideo = channel === 'WHATSAPP_VIDEO';
    const modeText = isTelephonic
      ? 'Online (Telephonic)'
      : isWhatsAppVideo
        ? 'Online (WhatsApp Video Call)'
        : 'Online (Google Meet)';
    const meetingInfo = isTelephonic
      ? 'Our HR team will call you on your registered phone number at the scheduled time.'
      : isWhatsAppVideo
        ? 'Our HR team will connect with you on WhatsApp Video Call at the scheduled time.'
        : vars.meetingLink?.trim()
          ? `Google Meet Link – ${vars.meetingLink.trim()}`
          : 'Google Meet Link – Joining details will be shared with you shortly.';

    return [
      `Dear ${vars.candidateName},`,
      '',
      `"Greetings from ${brand.name} HRD"`,
      '',
      `This is to inform you that, pertaining to your application for *${positionLabel}*, we have scheduled an online interview on *${dateLabel}*.`,
      '',
      'Also complete the Job Application Form using the link below without fail:',
      vars.formLink,
      '',
      `Interview Time – *${vars.arrivalTime}*`,
      `Mode – ${modeText}`,
      meetingInfo,
      ...(isTelephonic
        ? [
            '',
            'Please keep your phone available at the scheduled time.',
          ]
        : isWhatsAppVideo
          ? [
              'Dress Code – Formal Wear with Proper Grooming (Mandatory)',
              '',
              'Please ensure a stable internet connection and keep your phone available on WhatsApp.',
            ]
          : [
              'Dress Code – Formal Wear with Proper Grooming (Mandatory)',
              '',
              'Please ensure a stable internet connection and be ready at the scheduled time.',
            ]),
      '',
      'Regards',
      vars.recruiterName,
      'Talent Acquisition Team',
      brand.name,
    ].join('\n');
  }

  const branchLabel = vars.branchName.trim() || '(select location)';
  const maps = vars.mapsLink.trim() || '(select location link)';
  const extra = composeExtraInstructions(vars);

  return [
    `Dear ${vars.candidateName},`,
    '',
    `"Greetings from ${brand.name} HRD"`,
    '',
    `This is to inform you that, pertaining to your application for *${positionLabel}*, we have scheduled a direct interview on *${dateLabel}* at ${brand.name}, *${branchLabel}*. Please bring an updated bio-data and a passport size photo.`,
    '',
    'Also complete the Job Application Form using the link below without fail:',
    vars.formLink,
    '',
    `Reporting Time – *${vars.arrivalTime}*`,
    'Dress Code – Formal Wear with Proper Grooming (Mandatory)',
    extra,
    '',
    'Location Link –',
    maps,
    '',
    'Regards',
    vars.recruiterName,
    'Talent Acquisition Team',
    brand.name,
  ].join('\n');
}

export function formatVisitDate(input: Date | string): string {
  const d = typeof input === 'string' ? new Date(input) : input;
  if (Number.isNaN(d.getTime())) return typeof input === 'string' ? input : '';
  return formatDate(d);
}

/** ISO date (yyyy-mm-dd) for <input type="date"> from display string or ISO. */
export function toDateInputValue(visitDate: string): string {
  if (!visitDate.trim()) return '';
  if (/^\d{4}-\d{2}-\d{2}$/.test(visitDate)) return visitDate;
  
  let parseStr = visitDate;
  // Handle DD-MM-YYYY, DD/MM/YYYY, or DD.MM.YYYY
  const match = visitDate.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$/);
  if (match) {
    // Convert to YYYY-MM-DD for Date parsing
    parseStr = `${match[3]}-${match[2].padStart(2, '0')}-${match[1].padStart(2, '0')}`;
  }

  const d = new Date(parseStr);
  if (Number.isNaN(d.getTime())) return '';
  const yyyy = d.getFullYear();
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  return `${yyyy}-${mm}-${dd}`;
}

export function whatsappInviteFieldErrors(
  vars: WhatsAppTemplateVars
): Partial<Record<keyof WhatsAppTemplateVars, string>> {
  const errors: Partial<Record<keyof WhatsAppTemplateVars, string>> = {};
  if (!sanitizeWhatsAppPosition(vars.position)) {
    errors.position = 'Position is required.';
  }
  if (!vars.visitDate.trim()) {
    errors.visitDate = 'Visit date is required.';
  }
  if (vars.mode !== 'ONLINE') {
    if (!vars.branchName.trim() || !vars.mapsLink.trim()) {
      errors.branchName = 'Location is required.';
    }
  }
  return errors;
}

export function canSendWhatsAppInvite(vars: WhatsAppTemplateVars): boolean {
  return Object.keys(whatsappInviteFieldErrors(vars)).length === 0;
}

export function defaultTemplateVars(input: {
  brand?: string | null;
  candidateName: string;
  position?: string;
  formLink?: string;
  branchName?: string;
  visitDate?: Date | string | null;
  mapsLink?: string | null;
  recruiterName?: string;
  arrivalTime?: string;
  extraInstructions?: string;
  meetingPoint?: string;
  touchPoint1?: string;
  touchPoint2?: string;
  mode?: 'IN_PERSON' | 'ONLINE';
  onlinePlatform?: OnlineInterviewChannel;
  meetingLink?: string;
}): WhatsAppTemplateVars {
  const visitDate =
    input.visitDate == null || input.visitDate === ''
      ? ''
      : formatVisitDate(input.visitDate);

  return {
    brand: input.brand || null,
    candidateName: input.candidateName,
    position: sanitizeWhatsAppPosition(input.position),
    formLink: input.formLink || '(form link will appear after save)',
    // Location + maps chosen explicitly via place picker
    branchName: '',
    visitDate,
    arrivalTime: input.arrivalTime?.trim() || '9:15 AM',
    mapsLink: '',
    recruiterName: input.recruiterName || 'HR Team',
    extraInstructions: input.extraInstructions?.trim() || (getBrandConfig(input.brand).key === 'RIVER' ? DEFAULT_RIVER_EXTRA : DEFAULT_EXTRA),
    meetingPoint: input.meetingPoint?.trim() || '',
    touchPoint1: input.touchPoint1?.trim() || '',
    touchPoint2: input.touchPoint2?.trim() || '',
    mode: input.mode || 'IN_PERSON',
    onlinePlatform: input.onlinePlatform || 'GOOGLE_MEET',
    meetingLink: input.meetingLink?.trim() || '',
  };
}

export function loadStoredTemplateVars(candidateId: string): Partial<WhatsAppTemplateVars> | null {
  try {
    const raw = localStorage.getItem(`whatsapp-template:${candidateId}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<WhatsAppTemplateVars> & { inviteType?: string };
    delete parsed.inviteType;
    return parsed;
  } catch {
    return null;
  }
}

export function storeTemplateVars(candidateId: string, vars: WhatsAppTemplateVars) {
  localStorage.setItem(`whatsapp-template:${candidateId}`, JSON.stringify(vars));
}

function filled(value?: string | null): string {
  return (value || '').trim();
}

function visitDateLabel(value?: string | Date | null): string {
  if (!value) return '';
  const label = formatVisitDate(value);
  return !label || label === '-' ? '' : label;
}

/** Server visit fields win; this-browser localStorage only fills gaps from older saves. */
export function mergeWhatsAppVars(input: {
  brand?: string | null;
  candidateId: string;
  fullName: string;
  positionAppliedFor?: string | null;
  department?: string | null;
  experience?: string | null;
  shareUrl?: string | null;
  visitBranch?: string | null;
  visitDate?: string | Date | null;
  visitTime?: string | null;
  visitMapsLink?: string | null;
  visitInstructions?: string | null;
  extraInstructions?: string | null;
  storedTemplate?: Partial<WhatsAppTemplateVars> | null;
  recruiterName?: string | null;
}): WhatsAppTemplateVars {
  const local = loadStoredTemplateVars(input.candidateId) || {};
  const stored = input.storedTemplate || {};
  const defaults = defaultTemplateVars({
    brand: input.brand,
    candidateName: input.fullName,
    position: positionForWhatsApp({
      positionAppliedFor: input.positionAppliedFor,
      department: input.department,
      experience: input.experience,
    }),
    formLink: input.shareUrl || '',
    extraInstructions: input.extraInstructions,
    recruiterName: input.recruiterName,
  });
  return {
    ...defaults,
    ...local,
    ...stored,
    brand: input.brand || defaults.brand,
    candidateName: filled(input.fullName) || defaults.candidateName,
    position:
      sanitizeWhatsAppPosition(input.positionAppliedFor) ||
      sanitizeWhatsAppPosition(stored.position) ||
      sanitizeWhatsAppPosition(local.position) ||
      defaults.position,
    formLink: filled(input.shareUrl) || filled(stored.formLink) || filled(local.formLink) || defaults.formLink,
    branchName: filled(input.visitBranch) || filled(stored.branchName) || filled(local.branchName),
    mapsLink: filled(input.visitMapsLink) || filled(stored.mapsLink) || filled(local.mapsLink),
    visitDate: visitDateLabel(input.visitDate) || filled(stored.visitDate) || filled(local.visitDate),
    arrivalTime: filled(input.visitTime) || filled(stored.arrivalTime) || filled(local.arrivalTime) || defaults.arrivalTime,
    extraInstructions:
      filled(input.visitInstructions) ||
      filled(stored.extraInstructions) ||
      filled(local.extraInstructions) ||
      defaults.extraInstructions,
    meetingPoint: filled(stored.meetingPoint) || filled(local.meetingPoint) || defaults.meetingPoint,
    touchPoint1: filled(stored.touchPoint1) || filled(local.touchPoint1) || defaults.touchPoint1,
    touchPoint2: filled(stored.touchPoint2) || filled(local.touchPoint2) || defaults.touchPoint2,
    recruiterName: filled(stored.recruiterName) || filled(local.recruiterName) || defaults.recruiterName,
    mode: (stored.mode === 'ONLINE' || local.mode === 'ONLINE' ? 'ONLINE' : 'IN_PERSON') as 'IN_PERSON' | 'ONLINE',
    onlinePlatform: (
      stored.onlinePlatform === 'TELEPHONIC' || stored.onlinePlatform === 'WHATSAPP_VIDEO'
        ? stored.onlinePlatform
        : !stored.onlinePlatform && (local.onlinePlatform === 'TELEPHONIC' || local.onlinePlatform === 'WHATSAPP_VIDEO')
          ? local.onlinePlatform
          : 'GOOGLE_MEET'
    ) as OnlineInterviewChannel,
    meetingLink: filled(stored.meetingLink) || filled(local.meetingLink) || '',
  };
}

const URL_REGEX = /(https?:\/\/[^\s]+)/g;

export function isWhatsAppUrl(text: string): boolean {
  return /^https?:\/\//i.test(text);
}

/** Split message into text and URL segments for preview rendering */
export function splitMessageLinks(text: string): string[] {
  return text.split(URL_REGEX).filter((part) => part.length > 0);
}

export function indianWhatsAppNumber(phone: string): string {
  const digits = phone.replace(/\D/g, '');
  if (digits.startsWith('91') && digits.length >= 12) return digits;
  if (digits.length === 10) return `91${digits}`;
  return digits;
}

export function openWhatsAppChat(phone: string, message: string): Window | null {
  const to = indianWhatsAppNumber(phone);
  if (!to) return null;
  return window.open(`https://wa.me/${to}?text=${encodeURIComponent(message)}`, '_blank', 'noopener,noreferrer');
}

export const JERRY_WHATSAPP_PHONE = '9895874690';

export function buildApproverWhatsAppMessage(input: {
  candidateName: string;
  candidateCode?: string | null;
  position?: string | null;
  department?: string | null;
  branch?: string | null;
  link: string;
}): string {
  const details = [
    `Candidate: ${input.candidateName}${input.candidateCode ? ` (${input.candidateCode})` : ''}`,
    input.position ? `Position: ${input.position}` : '',
    input.department ? `Department: ${input.department}` : '',
    input.branch ? `Branch: ${input.branch}` : '',
  ].filter(Boolean);

  return [
    'Dear Sir,',
    '',
    'A candidate dossier is ready for your review and approval on the Nippon Recruitment Portal:',
    '',
    ...details,
    '',
    `Open Dossier: ${input.link}`,
    '',
    'Please review the Application Form, Resume, Technical Test results, and CSS, add your interview notes, and click Approve Candidate.',
    '',
    'Regards,',
    'Head Office HR',
  ].join('\n');
}

export function buildInterviewerWhatsAppMessage(input: {
  brand?: string | null;
  interviewerName: string;
  candidateName: string;
  interviewTitle: string;
  link: string;
}): string {
  return [
    `Hi ${input.interviewerName},`,
    '',
    `Please complete the evaluation form for *${input.candidateName}* (${input.interviewTitle}):`,
    input.link,
    '',
    `${getBrandConfig(input.brand).name} HR`,
  ].join('\n');
}

export function evalScheduleLabels(scheduledTime?: string | null): { dateStr: string; timeStr: string } {
  let dateStr = 'TBD';
  let timeStr = 'TBD';
  const targetTime = scheduledTime || new Date().toISOString();
  const parsedDate = new Date(targetTime);
  if (!Number.isNaN(parsedDate.getTime())) {
    dateStr = formatDate(parsedDate);
    timeStr = formatTime(parsedDate);
  }
  return { dateStr, timeStr };
}

export function buildTechnicalTestWhatsAppMessage(input: {
  brand?: string | null;
  candidateName: string;
  position: string;
  link: string;
  date?: string;
  time?: string;
}): string {
  const lines = [
    `Dear ${input.candidateName},`,
    '',
    `Please complete your technical test for *${input.position}*:`,
    input.link,
  ];
  if (input.date && input.date !== 'TBD') lines.push('', `Date: ${input.date}`);
  if (input.time && input.time !== 'TBD') lines.push(`Time: ${input.time}`);
  lines.push('', `${getBrandConfig(input.brand).name} HR`);
  return lines.join('\n');
}

export const NIPPON_HO_MEETING_POINT =
  'Nippon Toyota, Kalamassery (Floor 3rd – Sales Training Room / HR Department)';
export const NIPPON_HO_MAPS_LINK =
  'https://www.google.com/maps/dir/10.0517264,76.3289828/Nippon+Toyota+Kalamassery/@10.0532732,76.320385,16z/data=!3m1!4b1!4m9!4m8!1m1!4e1!1m5!1m1!1s0x3b080c2db1f58613:0x58a056812a3dd924!2m2!1d76.3213193!2d10.054305';

export function buildHeadOfficeInterviewWhatsAppMessage(input: {
  brand?: string | null;
  candidateName: string;
  position: string;
  date: string;
  time: string;
  mode: string;
  locationOrLink: string;
  recruiterName: string;
  onlinePlatform?: OnlineInterviewChannel | '';
}): string {
  const brand = getBrandConfig(input.brand);
  const isRiver = brand.key === 'RIVER';
  const isOnline = input.mode.trim().toLowerCase() === 'online';

  if (isOnline) {
    const cleanLink = input.locationOrLink.trim();
    const isTelephonic =
      input.onlinePlatform === 'TELEPHONIC' ||
      cleanLink.toLowerCase() === 'telephonic';
    const isWhatsAppVideo =
      input.onlinePlatform === 'WHATSAPP_VIDEO' ||
      cleanLink.toLowerCase() === 'whatsapp video call';
    const hasCustomMeetLink = Boolean(
      cleanLink &&
      cleanLink !== 'Location or link not set' &&
      cleanLink.toLowerCase() !== 'google meet' &&
      cleanLink.toLowerCase() !== 'telephonic' &&
      cleanLink.toLowerCase() !== 'whatsapp video call'
    );
    const modeDisplay = isTelephonic
      ? 'Online (Telephonic)'
      : isWhatsAppVideo
        ? 'Online (WhatsApp Video Call)'
        : input.onlinePlatform === 'GOOGLE_MEET' || hasCustomMeetLink || cleanLink.toLowerCase() === 'google meet'
          ? 'Online (Google Meet)'
          : input.mode;

    return [
      `Dear ${input.candidateName},`,
      '',
      `Your Head Office interview for *${input.position}* is scheduled.`,
      '',
      `Date: *${input.date}*`,
      `Reporting time: *${input.time}*`,
      `Mode: ${modeDisplay}`,
      ...(isTelephonic
        ? [
            '',
            `Our ${brand.name} Head Office team will call you on your registered phone number at the scheduled time.`,
            '',
            'Please keep your phone available.',
          ]
        : isWhatsAppVideo
          ? [
              '',
              `Our ${brand.name} Head Office team will connect with you via WhatsApp Video Call on your registered phone number at the scheduled time.`,
              '',
              'Please keep your phone available on WhatsApp with a stable internet connection.',
            ]
          : hasCustomMeetLink
            ? [
                `Google Meet Link: ${cleanLink}`,
                '',
                'Please join on time and ensure a stable internet connection.',
              ]
            : [
                '',
                `More details about the ${input.onlinePlatform === 'GOOGLE_MEET' ? 'Google Meet interview' : 'online meeting'}, including the joining link, will be shared with you shortly.`,
                '',
                'Please be ready at the scheduled time.',
                '',
                'Please keep your phone available for the joining details.',
              ]),
      '',
      'Regards',
      input.recruiterName,
      `${brand.name} HR`,
    ].join('\n');
  }

  const meetingPoint =
    input.locationOrLink.trim() && input.locationOrLink.trim() !== 'Location or link not set'
      ? input.locationOrLink.trim()
      : isRiver
        ? 'River HR desk'
        : NIPPON_HO_MEETING_POINT;

  if (isRiver) {
    return [
      `Dear ${input.candidateName},`,
      '',
      `"Greetings from ${brand.name} HRD"`,
      '',
      `This is to inform you that, pertaining to your application for *${input.position}*, we have scheduled a direct interview on *${input.date}* at ${brand.name}.`,
      '',
      `Reporting Time – *${input.time}*`,
      'Dress Code – Formal Wear with Proper Grooming (Mandatory)',
      `Meeting Point – ${meetingPoint}`,
      'Touch Point 1 – River Talent Acquisition',
      '',
      'Please bring an updated bio-data and a passport size photo.',
      '',
      'Regards',
      'Talent Acquisition Team',
      brand.name,
    ].join('\n');
  }

  return [
    `Dear ${input.candidateName},`,
    '',
    '"Greetings from Nippon HRD"',
    '',
    `This is to inform you that, pertaining to your application for *${input.position}*, we have scheduled a Direct interview on *${input.date}* at Nippon Toyota, Kalamassery.`,
    '',
    `Reporting Time – *${input.time}*`,
    'Dress Code – Formal Wear with Proper Grooming (Mandatory)',
    `Meeting Point – ${meetingPoint}`,
    'Touch Point 1 – Sreehari (HRD) 8606986060',
    'Touch Point 2 – Mathew (HRD) 9544286099',
    `Location Link – ${NIPPON_HO_MAPS_LINK}`,
    '',
    'Please bring an updated bio-data and a passport size photo.',
    '',
    'Regards',
    'Talent Acquisition Team',
    'Nippon Toyota',
    '9544286099',
  ].join('\n');
}
