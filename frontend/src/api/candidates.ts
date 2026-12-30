import type { Candidate, ResumeDocument, ActivityLog } from '../types';
export interface CommunicationRecord {
  id: string;
  candidate_id: string;
  channel: 'WHATSAPP' | 'EMAIL' | 'PHONE_CALL' | string;
  type: 'WHATSAPP' | 'EMAIL' | 'PHONE_CALL';
  direction: 'INCOMING' | 'OUTGOING';
  status: 'PENDING' | 'SENT' | 'DELIVERED' | 'FAILED' | 'READ';
  recipient?: string | null;
  subject?: string | null;
  content_preview: string;
  preview: string;
  external_message_id?: string | null;
  created_by?: string | null;
  sender?: string | null;
  created_at: string;
  sent_at?: string | null;
  failure_reason?: string | null;
}
import { request } from './client';
import { setCachedCandidateEvaluations } from './evaluations';
import { candidateQueryParams, type CandidateListQueryState } from '../lib/candidateListQuery';
import { preparePhotoForUpload } from '../lib/imageCompression';

export interface PaginatedCandidates {
  data: Candidate[];
  total_count: number;
  page: number;
  limit: number;
}

export const getCandidates = async (
  page: number = 1,
  limit: number = 50,
  queryState?: CandidateListQueryState,
  signal?: AbortSignal,
  includeWorkState = true,
): Promise<PaginatedCandidates> => {
  const query = candidateQueryParams(queryState ?? {
    search: '', stages: [], offerStatuses: [], branches: [], sources: [], position: '', nextActions: [],
    createdDate: '', sentDate: '', sortBy: 'created_at', sortDirection: 'desc',
  }, page, limit);
  if (!includeWorkState) query.set('include_work_state', 'false');

  const response = await request('GET', `/candidates?${query.toString()}`, undefined, { signal });
  return response.data;
};

export const getCandidateWorkStates = async (
  candidateIds: string[],
  signal?: AbortSignal,
): Promise<Record<string, Candidate['work_state']>> => {
  if (candidateIds.length === 0) return {};
  const query = new URLSearchParams();
  candidateIds.forEach((id) => query.append('candidate_id', id));
  const response = await request('GET', `/candidates/work-states?${query.toString()}`, undefined, { signal });
  return response.data;
};

export const getQueueCounts = async (
  queryState?: CandidateListQueryState,
  signal?: AbortSignal,
): Promise<Record<string, number>> => {
  const query = candidateQueryParams(queryState ?? {
    search: '', stages: [], offerStatuses: [], branches: [], sources: [], position: '', queue: '', nextActions: [],
    createdDate: '', sentDate: '', sortBy: 'created_at', sortDirection: 'desc',
  }, 1, 1);
  query.delete('page');
  query.delete('limit');
  query.delete('queue');
  const response = await request('GET', `/candidates/queue-counts?${query.toString()}`, undefined, { signal });
  return response.data;
};

export const downloadCandidatesCsv = async (queryState: CandidateListQueryState): Promise<Blob> => {
  const query = candidateQueryParams(queryState, 1, 200);
  query.delete('page');
  query.delete('limit');
  const response = await request('GET', `/candidates/export.csv?${query.toString()}`, undefined, { responseType: 'blob' });
  return response.data as Blob;
};

const inFlightCandidateMap = new Map<string, Promise<Candidate | undefined>>();
const candidateCache = new Map<string, { data: Candidate; ts: number }>();

export const invalidateCandidateCache = (id?: string) => {
  if (id) {
    candidateCache.delete(id);
    resumeBlobCache.delete(id);
    inFlightCandidateMap.delete(id);
    inFlightResumeBlobMap.delete(id);
  } else {
    candidateCache.clear();
    resumeBlobCache.clear();
    inFlightCandidateMap.clear();
    inFlightResumeBlobMap.clear();
  }
};

export const setCachedCandidate = (candidate: Candidate) => {
  candidateCache.set(candidate.id, { data: candidate, ts: Date.now() });
};

export const getCandidateById = async (id: string, signal?: AbortSignal): Promise<Candidate | undefined> => {
  const cached = candidateCache.get(id);
  if (cached && Date.now() - cached.ts < 5000) {
    return cached.data;
  }

  let inFlight = inFlightCandidateMap.get(id);
  if (!inFlight) {
    inFlight = request('GET', `/candidates/${id}`, undefined)
      .then((response) => {
        if (response.data) {
          candidateCache.set(id, { data: response.data, ts: Date.now() });
          if (response.data.evaluations) {
            setCachedCandidateEvaluations(id, response.data.evaluations);
          }
        }
        return response.data as Candidate;
      })
      .finally(() => {
        inFlightCandidateMap.delete(id);
      });
    inFlightCandidateMap.set(id, inFlight);
  }

  if (signal) {
    if (signal.aborted) throw new DOMException('Aborted', 'AbortError');
    return new Promise((resolve, reject) => {
      const onAbort = () => reject(new DOMException('Aborted', 'AbortError'));
      signal.addEventListener('abort', onAbort, { once: true });
      inFlight!
        .then((res) => {
          signal.removeEventListener('abort', onAbort);
          resolve(res);
        })
        .catch((err) => {
          signal.removeEventListener('abort', onAbort);
          reject(err);
        });
    });
  }

  return inFlight;
};

export const updateCandidateRawData = async (id: string, rawData: Record<string, any>): Promise<Candidate> => {
  invalidateCandidateCache(id);
  const response = await request('PATCH', `/candidates/${id}/profile/raw_data`, { raw_data: rawData });
  return response.data;
};

export const updateCandidateDepartment = async (
  id: string,
  department: string,
  positionAppliedFor?: string,
  experience?: string,
  source?: string,
  sourceReference?: string,
): Promise<Candidate> => {
  invalidateCandidateCache(id);
  const response = await request('PATCH', `/candidates/${id}/department`, {
    department,
    ...(positionAppliedFor !== undefined ? { position_applied_for: positionAppliedFor } : {}),
    ...(experience !== undefined ? { experience } : {}),
    ...(source !== undefined ? { source } : {}),
    ...(sourceReference !== undefined ? { source_reference: sourceReference } : {}),
  });
  return response.data;
};

export const updateCandidateIdentity = async (
  id: string,
  fullName: string,
  phone: string,
  email?: string,
): Promise<Candidate> => {
  invalidateCandidateCache(id);
  const response = await request('PATCH', `/candidates/${id}/identity`, {
    full_name: fullName,
    phone,
    email: email || null,
  });
  return response.data;
};

export const createCandidate = async (candidateData: Partial<Candidate>): Promise<Candidate> => {
  const response = await request('POST', '/candidates', candidateData);
  return response.data;
};

export const uploadResume = async (candidateId: string, file: File, options?: { public?: boolean }): Promise<any> => {
  invalidateCandidateCache(candidateId);
  const formData = new FormData();
  formData.append('file', file);
  const path = options?.public ? `/candidates/${candidateId}/resume` : `/candidates/${candidateId}/resume`;
  const response = await request('POST', path, formData);
  return response.data;
};

export const getCandidateResume = async (candidateId: string): Promise<ResumeDocument> => {
  const response = await request('GET', `/candidates/${candidateId}/resume`);
  return response.data;
};

const inFlightResumeBlobMap = new Map<string, Promise<{ blob: Blob; fileName: string; contentType: string; sourceUrl: string }>>();
const resumeBlobCache = new Map<string, { data: { blob: Blob; fileName: string; contentType: string; sourceUrl: string }; ts: number }>();

/** Fetch resume PDF via metadata + direct CDN download (single loading flow with in-flight deduplication). */
export const fetchCandidateResumeBlob = async (
  candidateId: string,
  signal?: AbortSignal,
): Promise<{ blob: Blob; fileName: string; contentType: string; sourceUrl: string }> => {
  const cached = resumeBlobCache.get(candidateId);
  if (cached && Date.now() - cached.ts < 30000) {
    return cached.data;
  }

  let inFlight = inFlightResumeBlobMap.get(candidateId);
  if (!inFlight) {
    inFlight = (async () => {
      const meta = await getCandidateResume(candidateId);
      const response = await fetch(meta.download_url);
      if (!response.ok) {
        throw new Error('Failed to download resume file.');
      }
      const blob = await response.blob();
      const result = {
        blob,
        fileName: meta.file_name,
        contentType: meta.content_type || blob.type || 'application/octet-stream',
        sourceUrl: meta.download_url,
      };
      resumeBlobCache.set(candidateId, { data: result, ts: Date.now() });
      return result;
    })().finally(() => {
      inFlightResumeBlobMap.delete(candidateId);
    });
    inFlightResumeBlobMap.set(candidateId, inFlight);
  }

  if (signal) {
    if (signal.aborted) throw new DOMException('Aborted', 'AbortError');
    return new Promise((resolve, reject) => {
      const onAbort = () => reject(new DOMException('Aborted', 'AbortError'));
      signal.addEventListener('abort', onAbort, { once: true });
      inFlight!
        .then((res) => {
          signal.removeEventListener('abort', onAbort);
          resolve(res);
        })
        .catch((err) => {
          signal.removeEventListener('abort', onAbort);
          reject(err);
        });
    });
  }

  return inFlight;
};

export interface PublicCandidateBasic {
  full_name: string;
  phone: string;
  email?: string;
  source: string;
  position_applied_for: string;
  experience?: string;
  has_resume?: boolean;
  token?: string;
  brand?: string;
}

export const publicApplyCandidate = async (candidateData: any, hrId: string): Promise<PublicCandidateBasic> => {
  const response = await request('POST', `/candidates/public-apply?hr_id=${hrId}`, candidateData);
  return response.data;
};

export const getRecruiterPublic = async (hrId: string): Promise<{ full_name: string; branch_location?: string; brand?: string }> => {
  const response = await request('GET', `/auth/users/${hrId}/public`);
  return response.data;
};

export const publicGetBasicCandidate = async (token: string): Promise<PublicCandidateBasic> => {
  const response = await request('GET', `/candidates/public-basic/${token}`);
  return response.data;
};

export const publicUpdateBasicCandidate = async (token: string, data: any): Promise<PublicCandidateBasic> => {
  const response = await request('POST', `/candidates/public-update-basic/${token}`, data);
  return response.data;
};

export const publicGetFullStatus = async (token: string): Promise<{
  full_name: string;
  is_awaiting_full_fill: boolean;
  pre_form_status?: string;
  pre_form_expires_at?: string;
  position_applied_for?: string;
  branch_location?: string;
  brand?: string;
}> => {
  const response = await request('GET', `/candidates/public-full-status/${token}`);
  return response.data;
};

export const publicApplyFullCandidate = async (
  token: string,
  data: any,
  files?: { resume?: File | null; photo?: File | null }
): Promise<PublicCandidateBasic> => {
  // Keep attachments separate from the final JSON payload because Vercel can
  // reject a combined multipart request once the total payload is too large.
  // The batch manifest preserves the file-before-text gate while reducing the
  // authorization and confirmation round trips to one each.
  const uploadFiles = [
    files?.photo ? { kind: 'photo' as const, file: files.photo } : null,
    files?.resume ? { kind: 'resume' as const, file: files.resume } : null,
  ].filter((entry): entry is { kind: 'photo' | 'resume'; file: File } => Boolean(entry));
  if (uploadFiles.length > 0) {
    await uploadPublicCandidateFiles(token, uploadFiles);
  }
  try {
    const response = await request('POST', `/candidates/public-apply-full/${token}`, data, {
      timeoutMs: 120_000,
      retryOnNetworkError: true,
    });
    return response.data;
  } catch (err: unknown) {
    // If an earlier attempt committed right as the mobile connection dropped,
    // the automatic retry sees HTTP 400 ("This form is not open for submission.").
    if (err && typeof err === 'object' && 'status' in err && (err as { status?: number }).status === 400) {
      try {
        const latest = await publicGetFullStatus(token);
        if (latest.pre_form_status === 'SUBMITTED') {
          return {
            full_name: latest.full_name,
            phone: String(data?.mobileNumber || data?.contactNumber || ''),
            email: data?.emailId || undefined,
            source: String(data?.sourceOfOpening || 'Unknown'),
            position_applied_for: latest.position_applied_for || String(data?.positionAppliedFor || ''),
            experience: data?.previousExperience ? 'Experienced' : 'Fresher',
            brand: latest.brand,
            token,
          };
        }
      } catch {
        // Ignore follow-up status check error and rethrow the original failure.
      }
    }
    throw err;
  }
};

export const updateCandidateStage = async (
  candidateId: string,
  toStage: string,
  remarks?: string,
  rawData?: Record<string, any>,
  sendRejectionEmail?: boolean
): Promise<Candidate> => {
  invalidateCandidateCache(candidateId);
  const response = await request('POST', `/candidates/${candidateId}/transition`, {
    to_stage: toStage,
    remarks,
    ...(rawData ? { raw_data: rawData } : {}),
    ...(sendRejectionEmail !== undefined ? { send_rejection_email: sendRejectionEmail } : {}),
  });
  if (response.data) {
    candidateCache.set(candidateId, { data: response.data, ts: Date.now() });
  }
  return response.data;
};

export const completeTechnicalTestVerification = async (candidateId: string): Promise<Candidate> => {
  invalidateCandidateCache(candidateId);
  const response = await request('POST', `/candidates/${candidateId}/technical-test/complete`);
  return response.data;
};

export const completeBackgroundVerification = async (candidateId: string): Promise<Candidate> => {
  invalidateCandidateCache(candidateId);
  const response = await request('POST', `/candidates/${candidateId}/background-verification/complete`);
  return response.data;
};

export const sendCandidateForApproval = async (
  candidateId: string,
  options?: { sendEmail?: boolean; channel?: 'EMAIL' | 'WHATSAPP' },
): Promise<Candidate> => {
  invalidateCandidateCache(candidateId);
  const params = new URLSearchParams();
  if (options?.sendEmail === false) params.set('send_email', 'false');
  if (options?.channel) params.set('channel', options.channel);
  const query = params.toString();
  const response = await request(
    'POST',
    `/candidates/${candidateId}/send-for-approval${query ? `?${query}` : ''}`,
  );
  if (response.data) {
    candidateCache.set(candidateId, { data: response.data, ts: Date.now() });
  }
  return response.data;
};

export const submitApproverDecision = async (
  candidateId: string,
  payload: { action: 'APPROVE' | 'SAVE_NOTES'; interview_notes?: string },
): Promise<Candidate> => {
  invalidateCandidateCache(candidateId);
  const response = await request('POST', `/candidates/${candidateId}/approver-decision`, payload);
  if (response.data) {
    candidateCache.set(candidateId, { data: response.data, ts: Date.now() });
  }
  return response.data;
};

export interface SalaryDataUpdatePayload {
  designation?: string;
  department?: string;
  level?: string;
  branch?: string;
  proposed_doj?: string;
  basic_da: number;
  hra?: number;
  travel?: number;
  hostel?: number;
  children_education?: number;
  conveyance?: number;
  mobile?: number;
  branch_allowance?: number;
  fixed_incentive?: number;
  incentive_remarks?: string;
}

export const updateSalaryData = async (
  candidateId: string,
  payload: SalaryDataUpdatePayload,
): Promise<Candidate> => {
  invalidateCandidateCache(candidateId);
  const response = await request('PATCH', `/candidates/${candidateId}/salary-data`, payload);
  return response.data;
};

export const sendOfferLetter = async (
  candidateId: string,
  fields?: Record<string, string | boolean>,
): Promise<Candidate> => {
  invalidateCandidateCache(candidateId);
  const response = await request('POST', `/candidates/${candidateId}/offer-letter/send`, fields || {});
  return response.data;
};

export const downloadCandidatesExcel = async (queryState?: CandidateListQueryState): Promise<Blob> => {
  const query = queryState ? candidateQueryParams(queryState, 1, 200) : new URLSearchParams();
  query.delete('page');
  query.delete('limit');
  const qs = query.toString();
  const path = qs ? `/candidates/export.xlsx?${qs}` : '/candidates/export.xlsx';
  const response = await request('GET', path, undefined, {
    headers: {
      Accept: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    },
    responseType: 'blob',
  });
  return response.data as Blob;
};

export const updateOfferResponse = async (
  candidateId: string,
  status: 'ACCEPTED' | 'DECLINED',
  reason?: string,
): Promise<Candidate> => {
  const response = await request('POST', `/candidates/${candidateId}/offer-response`, { status, reason });
  return response.data;
};

export const getOfferAcceptanceEmailPreview = async (candidateId: string): Promise<{ subject: string; body_html: string }> => {
  const response = await request('GET', `/candidates/${candidateId}/offer-acceptance-email/preview`);
  return response.data;
};

export const sendOfferAcceptanceEmail = async (candidateId: string, payload?: { subject?: string; body_html?: string }): Promise<Candidate> => {
  const response = await request('POST', `/candidates/${candidateId}/offer-acceptance-email/send`, payload);
  return response.data;
};

export const resendHeadOfficeForwardingEmail = async (candidateId: string): Promise<Candidate> => {
  const response = await request('POST', `/candidates/${candidateId}/head-office-forwarding-email/resend`);
  return response.data;
};

export const resendRejectionEmail = async (candidateId: string): Promise<Candidate> => {
  const response = await request('POST', `/candidates/${candidateId}/rejection-email/resend`);
  return response.data;
};

export const resendOnHoldEmail = async (candidateId: string): Promise<Candidate> => {
  const response = await request('POST', `/candidates/${candidateId}/on-hold-email/resend`);
  return response.data;
};

export interface SalaryUploadMatch {
  id: string;
  candidate_id: string;
  full_name: string;
  branch?: string | null;
  department?: string | null;
}

export interface SalaryUploadSkip {
  name: string;
  reason: string;
  matches?: SalaryUploadMatch[];
}

export interface SalaryProposed {
  id: string;
  candidate_id: string;
  full_name: string;
  branch?: string | null;
  department?: string | null;
  total_salary?: number | null;
  total_allowance?: number | null;
  others?: number | null;
  gross_salary?: number | null;
  joining_date?: string | null;
  warnings: string[];
}

export interface SalaryUploadResult {
  message: string;
  format: string;
  preview?: boolean;
  updated_count: number;
  not_found_count: number;
  proposed?: SalaryProposed[];
  updated: { id: string; full_name: string; candidate_id: string }[];
  skipped: SalaryUploadSkip[];
}

export const uploadSalarySheet = async (
  file: File,
  opts?: { candidateId?: string; preview?: boolean },
): Promise<SalaryUploadResult> => {
  const formData = new FormData();
  formData.append('file', file);
  const query = new URLSearchParams();
  if (opts?.candidateId) query.set('candidate_id', opts.candidateId);
  query.set('preview', opts?.preview === false ? 'false' : 'true');
  const response = await request('POST', `/candidates/bulk-salary?${query.toString()}`, formData);
  return response.data;
};

export const unholdCandidate = async (candidateId: string, remarks?: string): Promise<Candidate> => {
  const response = await request('POST', `/candidates/${candidateId}/unhold`, { remarks });
  return response.data;
};

export const deleteCandidate = async (candidateId: string): Promise<void> => {
  await request('DELETE', `/candidates/${candidateId}`);
};

export const bulkDeleteCandidates = async (candidateIds: string[]): Promise<{ success_count: number; failed_ids: string[] }> => {
  const response = await request('POST', `/candidates/bulk-delete`, { candidate_ids: candidateIds });
  return response.data;
};

export const sendPreForm = async (candidateId: string): Promise<any> => {
  const response = await request('POST', `/candidates/${candidateId}/pre-form/send`);
  return response.data;
};

export const markPreFormSentManually = async (candidateId: string): Promise<Candidate> => {
  const response = await request('POST', `/candidates/${candidateId}/pre-form/mark-sent`);
  return response.data;
};

export const sendWhatsAppInvite = async (
  candidateId: string,
  variables: Record<string, string>
): Promise<any> => {
  const response = await request('POST', `/candidates/${candidateId}/wa-invite`, { variables });
  return response.data;
};

export const saveWhatsAppTemplate = async (
  candidateId: string,
  variables: Record<string, string>
): Promise<Candidate> => {
  const response = await request('PATCH', `/candidates/${candidateId}/wa-template`, variables);
  return response.data;
};

export const confirmWhatsAppInvite = async (
  candidateId: string,
  variables?: Record<string, string>
): Promise<Candidate> => {
  const response = await request('POST', `/candidates/${candidateId}/wa-invite/confirm`, variables);
  return response.data;
};

export const confirmOfferWhatsApp = async (candidateId: string): Promise<Candidate> => {
  const response = await request('POST', `/candidates/${candidateId}/offer-wa/confirm`);
  return response.data;
};

export const resendOfferWhatsApp = async (candidateId: string): Promise<Candidate> => {
  const response = await request('POST', `/candidates/${candidateId}/offer-wa/resend`);
  return response.data;
};

export const getActivityLogs = async (candidateId: string): Promise<ActivityLog[]> => {
  const response = await request('GET', `/candidates/${candidateId}/activity-logs`);
  return response.data;
};

export const getCandidateCommunications = async (candidateId: string): Promise<CommunicationRecord[]> => {
  const response = await request('GET', `/communications/candidate/${candidateId}`);
  return response.data;
};

export const resolveDuplicateCandidate = async (candidateId: string, action: 'MERGE' | 'NOT_DUPLICATE'): Promise<void> => {
  await request('POST', `/candidates/${candidateId}/resolve-duplicate`, { action });
};

export const uploadCandidatePhoto = async (candidateId: string, file: File): Promise<{ status: string, photo_url: string }> => {
  const formData = new FormData();
  formData.append('file', file);
  const response = await request('POST', `/candidates/${candidateId}/photo`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return response.data;
};

export const downloadCandidatePhoto = async (candidateId: string): Promise<Blob> => {
  const response = await request('GET', `/candidates/${candidateId}/photo/file`, undefined, {
    responseType: 'blob',
  });
  return response.data as Blob;
};

export const downloadCandidateCssPdf = async (candidateId: string): Promise<Blob> => {
  const response = await request('GET', `/pdf/candidates/${candidateId}/css`, undefined, {
    responseType: 'blob',
  });
  return response.data as Blob;
};

export const downloadCandidateApplicationPdf = async (candidateId: string): Promise<Blob> => {
  const response = await request('GET', `/pdf/candidates/${candidateId}/application`, undefined, {
    responseType: 'blob',
  });
  return response.data as Blob;
};

export function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadAndSaveCandidatePdf(
  candidate: { id: string; candidate_id?: string | null; full_name?: string | null },
  doc: 'css' | 'application',
): Promise<void> {
  const blob =
    doc === 'css'
      ? await downloadCandidateCssPdf(candidate.id)
      : await downloadCandidateApplicationPdf(candidate.id);
  const safeName = `${candidate.candidate_id ? `${candidate.candidate_id}_` : ''}${candidate.full_name || 'Candidate'}`
    .replace(/[^A-Za-z0-9._-]+/g, '_')
    .replace(/^_+|_+$/g, '') || 'Candidate';
  const suffix = doc === 'css' ? 'CSS' : 'Application_Form';
  triggerBlobDownload(blob, `${safeName}_${suffix}.pdf`);
}

export const uploadCandidateResume = async (candidateId: string, file: File): Promise<ResumeDocument> => {
  const formData = new FormData();
  formData.append('file', file);
  const response = await request('POST', `/candidates/${candidateId}/resume`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return response.data;
};

export const uploadPublicCandidatePhoto = async (token: string, file: File): Promise<{ status: string, photo_url: string }> => {
  const [manifest] = await uploadPublicCandidateFiles(token, [{ kind: 'photo', file }]);
  return { status: 'ok', photo_url: manifest.path };
};

export const uploadPublicCandidateResume = async (token: string, file: File): Promise<{ status: string, file_name: string }> => {
  const [manifest] = await uploadPublicCandidateFiles(token, [{ kind: 'resume', file }]);
  return { status: 'ok', file_name: manifest.file_name };
};

type PublicUploadKind = 'photo' | 'resume';
type PublicUploadFile = { kind: PublicUploadKind; file: File };
type PublicUploadManifest = {
  kind: PublicUploadKind;
  path: string;
  file_name: string;
  content_type: string;
  signed_url: string;
};

const MAX_PROXY_FALLBACK_BYTES = Math.floor(3.2 * 1024 * 1024);
const DIRECT_PUT_TIMEOUT_MS = 25_000;

function isDirectUploadNetworkError(error: unknown): boolean {
  if (error instanceof TypeError) return true;
  if (error instanceof DOMException && error.name === 'AbortError') return true;
  if (error instanceof Error) {
    return /failed to fetch|load failed|networkerror|network request failed|abort/i.test(error.message);
  }
  return false;
}

async function uploadPublicFileViaProxy(
  token: string,
  kind: PublicUploadKind,
  file: File,
): Promise<void> {
  const formData = new FormData();
  formData.append('file', file);
  const endpoint =
    kind === 'photo'
      ? `/candidates/public-photo/${token}`
      : `/candidates/public-resume/${token}`;
  await request('POST', endpoint, formData, { timeoutMs: 60_000, retryOnNetworkError: true });
}

async function uploadSinglePublicFile(
  token: string,
  manifest: PublicUploadManifest,
  file: File,
): Promise<{ manifest: PublicUploadManifest; viaProxy: boolean }> {
  let lastError: unknown;
  let shouldTryProxy = false;

  for (let attempt = 0; attempt < 2; attempt += 1) {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), DIRECT_PUT_TIMEOUT_MS);
    try {
      const uploadResponse = await fetch(manifest.signed_url, {
        method: 'PUT',
        headers: { 'Content-Type': manifest.content_type },
        body: file,
        signal: controller.signal,
      });
      if (!uploadResponse.ok) {
        if (uploadResponse.status >= 500) {
          shouldTryProxy = true;
        }
        throw new Error(`Storage upload failed (${uploadResponse.status}).`);
      }
      return { manifest, viaProxy: false };
    } catch (error: unknown) {
      if (isDirectUploadNetworkError(error)) {
        shouldTryProxy = true;
        lastError = new Error(
          `Network Error: We couldn't upload your ${manifest.kind}. This is usually caused by an Ad Blocker, a VPN, a restricted network, or a server configuration issue. Please turn off Ad Blockers and VPNs, or try a different browser.`,
        );
      } else {
        lastError = error;
      }
    } finally {
      window.clearTimeout(timer);
    }
  }

  if (shouldTryProxy) {
    if (file.size <= MAX_PROXY_FALLBACK_BYTES) {
      await uploadPublicFileViaProxy(token, manifest.kind, file);
      return { manifest, viaProxy: true };
    }
    throw new Error(
      `Your ${manifest.kind} could not be uploaded directly and exceeds the 3.2 MB fallback limit. Please upload a smaller file (under 3 MB) or switch networks.`,
    );
  }

  throw lastError;
}

async function uploadPublicCandidateFiles(
  token: string,
  files: PublicUploadFile[],
): Promise<PublicUploadManifest[]> {
  const preparedFiles = await Promise.all(
    files.map(async ({ kind, file }) => ({
      kind,
      file: kind === 'photo' ? await preparePhotoForUpload(file) : file,
    })),
  );

  const signed = await request('POST', `/candidates/public-upload-urls/${token}`, {
    files: preparedFiles.map(({ kind, file }) => ({
      kind,
      file_name: file.name,
      content_type: file.type || 'application/octet-stream',
      file_size: file.size,
    })),
  }, { timeoutMs: 45_000, retryOnNetworkError: true });
  const manifests = signed.data.files as PublicUploadManifest[];
  const byKind = new Map(preparedFiles.map((entry) => [entry.kind, entry.file]));
  if (manifests.length !== preparedFiles.length || manifests.some((manifest) => !byKind.has(manifest.kind))) {
    throw new Error('The upload manifest was incomplete. Please retry.');
  }

  // Upload sequentially so weak mobile connections do not split uplink bandwidth.
  const outcomes: Array<{ manifest: PublicUploadManifest; viaProxy: boolean }> = [];
  for (const manifest of manifests) {
    const file = byKind.get(manifest.kind);
    if (!file) throw new Error(`Missing ${manifest.kind} file.`);
    outcomes.push(await uploadSinglePublicFile(token, manifest, file));
  }

  const directManifests = outcomes.filter((item) => !item.viaProxy).map((item) => item.manifest);
  if (directManifests.length > 0) {
    await request('POST', `/candidates/public-upload-confirms/${token}`, {
      files: directManifests.map((manifest) => ({
        kind: manifest.kind,
        path: manifest.path,
        file_name: manifest.file_name,
        content_type: manifest.content_type,
        file_size: byKind.get(manifest.kind)?.size || 0,
      })),
    }, { timeoutMs: 45_000, retryOnNetworkError: true });
  }
  return manifests;
}
