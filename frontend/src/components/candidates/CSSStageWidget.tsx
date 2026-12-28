import { useState, useRef } from 'react';
import { Printer, Pencil, UserCheck, Download } from 'lucide-react';
import { usePrint } from '../../hooks/usePrint';
import { Button, Modal } from '../ui';
import type { Candidate, Evaluation } from '../../types';
import { HoReviewPacket } from './HoReviewPacket';
import { EditableCandidateSummarySheet } from './EditableCandidateSummarySheet';
import { EditableApplicationFormDocument } from './EditableApplicationFormDocument';
import {
  downloadAndSaveCandidatePdf,
  updateCandidateRawData,
  updateCandidateStage,
  uploadCandidatePhoto,
  uploadCandidateResume,
} from '../../api/candidates';
import { useAuth } from '../../auth';
import { extractError } from '../../lib/utils';
import { toast } from 'sonner';

interface CSSStageWidgetProps {
  candidate: Candidate;
  evaluations: Evaluation[];
  onUpdate: (candidate?: Candidate) => void;
  isReadOnly?: boolean;
}

export function CSSStageWidget({ candidate, evaluations, onUpdate, isReadOnly = false }: CSSStageWidgetProps) {
  const { user } = useAuth();
  const [isEditing, setIsEditing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isEditingApp, setIsEditingApp] = useState(false);
  const [isSavingApp, setIsSavingApp] = useState(false);
  const [showJoinedModal, setShowJoinedModal] = useState(false);
  const [isMarkingJoined, setIsMarkingJoined] = useState(false);
  const [downloadingDoc, setDownloadingDoc] = useState<'css' | 'app' | null>(null);

  const canMarkJoined =
    user?.role === 'HO_HR' &&
    !isReadOnly &&
    candidate.current_stage !== 'HIRED' &&
    candidate.current_stage !== 'REJECTED';

  const printRef = useRef<HTMLDivElement>(null);
  const handlePrint = usePrint({
    contentRef: printRef,
    documentTitle: `Candidate_Dossier_${candidate.full_name.replace(/\s+/g, '_')}`,
    pageStyle: `@page { size: A4 portrait; margin: 0; } html, body { margin: 0; padding: 0; background: white; -webkit-print-color-adjust: exact; print-color-adjust: exact; } .iaf-page-wrap { height: auto !important; max-height: none !important; overflow: visible !important; page-break-after: always !important; break-after: page !important; page-break-inside: auto !important; break-inside: auto !important; } .css-sheet, .iaf-sheet, .iaf-page { width: 210mm !important; min-height: 297mm !important; height: auto !important; max-height: none !important; overflow: visible !important; box-sizing: border-box !important; margin: 0 !important; padding: 12mm 12mm !important; box-shadow: none !important; border: none !important; }`,
  });

  const handleSave = async (updatedRawData: Record<string, unknown>, newPhotoFile?: File) => {
    setIsSaving(true);
    try {
      if (newPhotoFile) {
        toast.loading('Uploading candidate photo...', { id: 'save-css' });
        await uploadCandidatePhoto(candidate.id, newPhotoFile);
      }
      toast.loading('Saving Summary Sheet details...', { id: 'save-css' });
      const updatedCandidate = await updateCandidateRawData(candidate.id, updatedRawData);
      toast.success('Candidate Summary Sheet updated successfully!', { id: 'save-css' });
      setIsEditing(false);
      onUpdate(updatedCandidate);
    } catch (err: unknown) {
      toast.error(extractError(err, 'Failed to update Summary Sheet'), { id: 'save-css' });
    } finally {
      setIsSaving(false);
    }
  };

  const handleSaveApp = async (
    updatedRawData: Record<string, unknown>,
    newPhotoFile?: File,
    newResumeFile?: File
  ) => {
    setIsSavingApp(true);
    try {
      if (newPhotoFile) {
        toast.loading('Uploading photo...', { id: 'save-app' });
        await uploadCandidatePhoto(candidate.id, newPhotoFile);
      }
      if (newResumeFile) {
        toast.loading('Uploading resume...', { id: 'save-app' });
        await uploadCandidateResume(candidate.id, newResumeFile);
      }
      toast.loading('Saving application...', { id: 'save-app' });
      const updatedCandidate = await updateCandidateRawData(candidate.id, updatedRawData);
      toast.success('Application updated successfully!', { id: 'save-app' });
      setIsEditingApp(false);
      onUpdate(updatedCandidate);
    } catch (err: unknown) {
      toast.error(extractError(err, 'Failed to update application'), { id: 'save-app' });
    } finally {
      setIsSavingApp(false);
    }
  };

  const handleConfirmJoined = async () => {
    setIsMarkingJoined(true);
    try {
      const updatedCandidate = await updateCandidateStage(
        candidate.id,
        'HIRED',
        'Candidate onboarded under Apprenticeship / Internship (marked Joined from CSS).',
        {
          onboardingType: 'APPRENTICESHIP_INTERNSHIP',
          joinedViaCss: true,
        },
      );
      toast.success('Candidate marked as Joined (Apprenticeship / Internship).');
      setShowJoinedModal(false);
      onUpdate(updatedCandidate);
    } catch (err: unknown) {
      toast.error(extractError(err, 'Failed to mark candidate as Joined'));
    } finally {
      setIsMarkingJoined(false);
    }
  };

  const handleDownloadDoc = async (doc: 'css' | 'application') => {
    setDownloadingDoc(doc === 'css' ? 'css' : 'app');
    try {
      await downloadAndSaveCandidatePdf(candidate, doc);
    } catch (err: unknown) {
      toast.error(extractError(err, `Failed to download ${doc === 'css' ? 'CSS' : 'Application Form'}`));
    } finally {
      setDownloadingDoc(null);
    }
  };

  return (
    <div className="space-y-6 mt-2">
      {/* Top Action Bar */}
      {!isEditing && !isEditingApp && (
        <div className="flex flex-wrap justify-center items-center gap-3 mb-4 no-print">
          <Button
            variant="secondary"
            onClick={() => handlePrint()}
            className="flex items-center gap-2 px-4 py-2 border border-slate-200 hover:bg-slate-50 text-slate-700 font-semibold text-sm rounded-sm shadow-xs transition-all duration-200"
          >
            <Printer className="w-4 h-4" /> Print Dossier
          </Button>

          <Button
            type="button"
            variant="secondary"
            onClick={() => void handleDownloadDoc('css')}
            isLoading={downloadingDoc === 'css'}
            disabled={downloadingDoc !== null}
            className="flex items-center gap-2 px-4 py-2 border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 font-semibold text-sm rounded-sm shadow-xs transition-all duration-200"
          >
            <Download className="w-4 h-4" /> Download CSS
          </Button>

          <Button
            type="button"
            variant="secondary"
            onClick={() => void handleDownloadDoc('application')}
            isLoading={downloadingDoc === 'app'}
            disabled={downloadingDoc !== null}
            className="flex items-center gap-2 px-4 py-2 border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 font-semibold text-sm rounded-sm shadow-xs transition-all duration-200"
          >
            <Download className="w-4 h-4" /> Download Application
          </Button>

          {!isReadOnly && (
            <>
              <Button
                variant="secondary"
                onClick={() => setIsEditingApp(true)}
                className="flex items-center gap-2 px-4 py-2 bg-blue-50 text-blue-700 border border-blue-300 hover:bg-blue-100 font-bold text-sm rounded-sm shadow-xs transition-all duration-200"
              >
                <Pencil className="w-4 h-4" /> Edit Application
              </Button>

              <Button
                variant="secondary"
                onClick={() => setIsEditing(true)}
                className="flex items-center gap-2 px-4 py-2 bg-emerald-50 text-emerald-700 border border-emerald-300 hover:bg-emerald-100 font-bold text-sm rounded-sm shadow-xs transition-all duration-200"
              >
                <Pencil className="w-4 h-4" /> Edit Summary Sheet
              </Button>
            </>
          )}

          {canMarkJoined && (
            <Button
              type="button"
              variant="primary"
              onClick={() => setShowJoinedModal(true)}
              className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white border border-indigo-700 font-bold text-sm rounded-sm shadow-xs transition-all duration-200 cursor-pointer"
            >
              <UserCheck className="w-4 h-4" /> Joined
            </Button>
          )}
        </div>
      )}

      {/* Sheet Display */}
      {isEditingApp ? (
        <div className="iaf-screen-wrap">
          <div className="w-[210mm] mx-auto">
            <EditableApplicationFormDocument
              candidate={candidate}
              onSave={handleSaveApp}
              onCancel={() => setIsEditingApp(false)}
              isSaving={isSavingApp}
            />
          </div>
        </div>
      ) : isEditing ? (
        <div className="iaf-screen-wrap">
          <EditableCandidateSummarySheet
            candidate={candidate}
            evaluations={evaluations}
            onSave={handleSave}
            onCancel={() => setIsEditing(false)}
            isSaving={isSaving}
          />
        </div>
      ) : (
        <div className="iaf-screen-wrap">
          <div ref={printRef} className="w-[210mm] mx-auto">
            <HoReviewPacket
              candidate={candidate}
              evaluations={evaluations}
              includeCss={true}
            />
          </div>
        </div>
      )}

      <Modal
        isOpen={showJoinedModal}
        onClose={() => !isMarkingJoined && setShowJoinedModal(false)}
        title="Confirm Onboarding"
        size="sm"
      >
        <div className="p-6 space-y-4">
          <div className="rounded-lg border border-indigo-200 bg-indigo-50/70 p-3.5 text-sm text-indigo-950 font-medium">
            Are you sure this candidate is onboarding under <strong>Apprenticeship / Internship</strong>?
          </div>
          <p className="text-xs text-text-secondary">
            Confirming will mark <strong>{candidate.full_name}</strong> as <strong>Hired / Joined</strong> directly without going through Salary Sheet or Offer Letter.
          </p>
          <div className="flex justify-end gap-2.5 pt-4 border-t border-border">
            <Button
              type="button"
              variant="ghost"
              onClick={() => setShowJoinedModal(false)}
              disabled={isMarkingJoined}
            >
              No
            </Button>
            <Button
              type="button"
              variant="primary"
              onClick={() => void handleConfirmJoined()}
              isLoading={isMarkingJoined}
              className="bg-indigo-600 hover:bg-indigo-700 text-white"
            >
              Yes
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
