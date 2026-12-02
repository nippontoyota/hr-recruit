import { request } from './client';

export interface BottleneckStats {
  on_hold: number;
  pending_interviews: number;
}

export interface CandidateDetail {
  id: string;
  full_name: string;
  department: string | null;
  current_stage: string;
  created_at: string;
}

export interface BranchCandidateData {
  branch_name: string;
  candidates: CandidateDetail[];
}

export interface AdminDashboardStats {
  total_candidates: number;
  conversion_rate: number;
  stage_breakdown: Record<string, number>;
  bottlenecks: BottleneckStats;
  branch_data: BranchCandidateData[];
}

export const getAdminDashboardStats = async (): Promise<AdminDashboardStats> => {
  const response = await request('GET', '/admin/dashboard-stats');
  return response.data;
};

export const getBottlenecks = async (
  page: number = 1,
  limit: number = 50,
  search?: string,
  filterMode: string = 'ALL'
): Promise<any> => {
  const query = new URLSearchParams();
  query.append('page', page.toString());
  query.append('limit', limit.toString());
  if (search) query.append('search', search);
  if (filterMode) query.append('filter_mode', filterMode);

  const response = await request('GET', `/admin/bottlenecks?${query.toString()}`);
  return response.data;
};

// TEMPORARY: Admin-only candidate recovery helpers — remove after restoration.
export interface RestoreCandidatePreviewItem {
  id: string;
  candidate_id: string;
  full_name: string;
  phone: string;
  email: string | null;
  current_stage: string;
  branch_location: string | null;
  position_applied_for: string;
  already_exists: boolean;
  conflict_reason: string | null;
  missing_user_ids: string[];
  expected_photo_path: string | null;
  expected_resume_file_name: string | null;
  expected_resume_path: string | null;
  counts: {
    stage_history: number;
    evaluations: number;
    documents: number;
    communications: number;
    activity_logs: number;
    candidate_profiles: number;
  };
  bundle: Record<string, unknown>;
}

export interface RestoreAvailableUser {
  id: string;
  full_name: string;
  email: string;
  role: string;
  branch_location: string | null;
  is_active: boolean;
}

export interface RestorePreviewResponse {
  detected_tables: string[];
  candidates: RestoreCandidatePreviewItem[];
  available_users?: RestoreAvailableUser[];
}

export interface RestoreCommitResponse {
  status: string;
  id: string;
  candidate_id: string;
  full_name: string;
  uploaded_files: number;
  counts: Record<string, number>;
}

export const previewRestoreCandidates = async (payload: {
  raw_csv_text?: string;
  tables?: Record<string, string>;
}): Promise<RestorePreviewResponse> => {
  const response = await request('POST', '/admin/restore-candidates/preview', payload);
  return response.data;
};

export const commitRestoreCandidate = async (
  bundle: Record<string, unknown>,
  photo?: File | null,
  resume?: File | null,
  userIdMap?: Record<string, string | null>
): Promise<RestoreCommitResponse> => {
  const formData = new FormData();
  formData.append('bundle_json', JSON.stringify(bundle));
  if (userIdMap && Object.keys(userIdMap).length > 0) {
    formData.append('user_id_map_json', JSON.stringify(userIdMap));
  }
  if (photo) {
    formData.append('photo', photo);
  }
  if (resume) {
    formData.append('resume', resume);
  }
  const response = await request('POST', '/admin/restore-candidates/commit-one', formData, {
    timeoutMs: 60_000,
  });
  return response.data;
};
