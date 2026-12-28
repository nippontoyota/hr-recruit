import { useState, useRef, useEffect } from 'react';
import { Send, Printer, Pencil, CheckCircle2, Circle, ShieldAlert, Download } from 'lucide-react';
import { usePrint } from '../../hooks/usePrint';
import { toast } from 'sonner';
import { Button, Modal } from '../ui';
import {
  downloadAndSaveCandidatePdf,
  updateCandidateStage,
  updateCandidateRawData,
  uploadCandidatePhoto,
  uploadCandidateResume,
  completeTechnicalTestVerification,
  completeBackgroundVerification,
} from '../../api/candidates';
import type { Candidate, PipelineStage, Evaluation } from '../../types';
import { extractError } from '../../lib/utils';
import { useAuth } from '../../auth';
import { HoReviewPacket } from './HoReviewPacket';
import { EditableApplicationFormDocument } from './EditableApplicationFormDocument';

interface ApplicationStageWidgetProps {
  candidate: Candidate;
  evaluations: Evaluation[];
  onUpdate: (candidate?: Candidate) => void;
  navigateToStage?: (stage: PipelineStage) => void;
  isReadOnly?: boolean;
}

function HandoverChecklist({
  candidate,
  onUpdate,
  disabled,
  navigateToStage,
}: {
  candidate: Candidate;
  onUpdate: () => void;
  disabled: boolean;
  navigateToStage?: (stage: PipelineStage) => void;
}) {
  const [pending, setPending] = useState<'technical' | 'background' | null>(null);
  const technicalDone = Boolean(candidate.technical_test_verified);
  const backgroundDone = Boolean(candidate.background_verification_completed);

  const bgRaw = candidate.profile?.raw_data?.bg_verification as Record<string, any> | undefined;
  const hasBgData = Boolean(
    bgRaw && (
      bgRaw.meta?.completedAt ||
      bgRaw.locality?.overallFeedbackLocality ||
      bgRaw.locality?.anyIssueUpdated ||
      bgRaw.social?.overallFeedbackSocialMedia ||
      bgRaw.social?.politicalInterference ||
      bgRaw.employer?.overallFeedbackEmployer
    )
  );

  const markComplete = async (check: 'technical' | 'background') => {
    setPending(check);
    try {
      if (check === 'technical') {
        await completeTechnicalTestVerification(candidate.id);
        toast.success('Technical test verification marked complete.');
      } else {
        await completeBackgroundVerification(candidate.id);
        toast.success('Background verification marked complete.');
      }
      onUpdate();
    } catch (err) {
      toast.error(extractError(err, 'Failed to update completion status'));
    } finally {
      setPending(null);
    }
  };

  const ChecklistRow = ({
    label,
    done,
    check,
  }: {
    label: string;
    done: boolean;
    check: 'technical' | 'background';
  }) => (
    <div className="flex items-center justify-between gap-3 py-2">
      <div className="flex items-center gap-2">
        {done ? (
          <CheckCircle2 className="w-4 h-4 text-success shrink-0" />
        ) : (
          <Circle className="w-4 h-4 text-text-secondary shrink-0" />
        )}
        <span className={`text-sm font-medium ${done ? 'text-foreground' : 'text-text-secondary'}`}>
          {label}
        </span>
      </div>
      {done ? (
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-success">Completed</span>
          {check === 'background' && navigateToStage && (
            <button
              type="button"
              onClick={() => navigateToStage('BACKGROUND_VERIFICATION')}
              className="text-xs text-muted-foreground hover:text-primary underline font-medium"
            >
              View/Edit
            </button>
          )}
        </div>
      ) : check === 'background' && !hasBgData ? (
        <Button
          variant="secondary"
          className="text-xs py-1 px-3 text-primary border-primary/30 hover:bg-primary/5 font-semibold"
          onClick={() => {
            if (navigateToStage) {
              navigateToStage('BACKGROUND_VERIFICATION');
            } else {
              markComplete('background');
            }
          }}
          disabled={disabled}
        >
          Fill BG Form →
        </Button>
      ) : (
        <Button
          variant="secondary"
          className="text-xs py-1 px-3"
          onClick={() => markComplete(check)}
          isLoading={pending === check}
          disabled={disabled || pending !== null}
        >
          Mark Complete
        </Button>
      )}
    </div>
  );

  if (disabled && technicalDone && backgroundDone) {
    return null;
  }

  return (
    <div className="border border-border rounded-lg p-4 bg-background max-w-xl mx-auto mb-6">
      <p className="text-xs font-bold text-text-secondary uppercase mb-1">Head Office Handover Checklist</p>
      <p className="text-xs text-text-secondary mb-2">
        Both checks must be marked complete by Local HR before this candidate can be sent to Head Office.
      </p>
      <div className="divide-y divide-border">
        <ChecklistRow label="Technical test verification" done={technicalDone} check="technical" />
        <ChecklistRow label="Background verification" done={backgroundDone} check="background" />
      </div>
    </div>
  );
}

export function ApplicationStageWidget({ candidate, evaluations, onUpdate, navigateToStage, isReadOnly = false }: ApplicationStageWidgetProps) {
  const { user } = useAuth();
  const [isSending, setIsSending] = useState(false);
  const [showConfirmModal, setShowConfirmModal] = useState(false);
  const [evals, setEvals] = useState<Evaluation[]>(evaluations);
  const [isEditing, setIsEditing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isDownloadingPdf, setIsDownloadingPdf] = useState(false);

  useEffect(() => {
    setEvals(evaluations);
  }, [evaluations]);

  const handleSaveApplication = async (
    updatedRawData: Record<string, unknown>,
    newPhotoFile?: File,
    newResumeFile?: File
  ) => {
    try {
      setIsSaving(true);
      if (newPhotoFile) {
        toast.loading('Uploading candidate photo...', { id: 'save-application' });
        await uploadCandidatePhoto(candidate.id, newPhotoFile);
      }
      if (newResumeFile) {
        toast.loading('Uploading candidate resume...', { id: 'save-application' });
        await uploadCandidateResume(candidate.id, newResumeFile);
      }
      toast.loading('Saving application form details...', { id: 'save-application' });
      const updatedCandidate = await updateCandidateRawData(candidate.id, updatedRawData);
      toast.success('Application form updated successfully!', { id: 'save-application' });
      setIsEditing(false);
      onUpdate(updatedCandidate);
    } catch (err: unknown) {
      toast.error(extractError(err, 'Failed to update application form'), { id: 'save-application' });
    } finally {
      setIsSaving(false);
    }
  };

  const handoverReady = Boolean(candidate.technical_test_verified) && Boolean(candidate.background_verification_completed);

  const handleSendToHO = async () => {
    setIsSending(true);
    try {
      await updateCandidateStage(candidate.id, 'HO_INTERVIEW_INTIMATION' as PipelineStage, 'Application transferred to Head Office for interview intimation.');
      toast.success('Application sent to Head Office successfully!');
      setShowConfirmModal(false);
      onUpdate(); 
    } catch (err: any) {
      toast.error(extractError(err, 'Failed to send to Head Office'));
      setIsSending(false);
    }
  };

  const printRef = useRef<HTMLDivElement>(null);
  const handlePrint = usePrint({
    contentRef: printRef,
    documentTitle: `Application_${candidate.full_name.replace(/\s+/g, '_')}`,
    pageStyle: `@page { size: A4 portrait; margin: 0; } html, body { margin: 0; padding: 0; background: white; -webkit-print-color-adjust: exact; print-color-adjust: exact; } .iaf-doc { display: block !important; } .iaf-page-wrap { min-height: 0 !important; height: auto !important; max-height: none !important; overflow: visible !important; page-break-after: always !important; break-after: page !important; page-break-inside: auto !important; break-inside: auto !important; } .iaf-break { page-break-before: always !important; break-before: page !important; } .css-sheet, .iaf-sheet, .iaf-page { width: 210mm !important; min-height: 0 !important; height: auto !important; max-height: none !important; overflow: visible !important; box-sizing: border-box !important; margin: 0 !important; padding: 12mm 12mm !important; box-shadow: none !important; border: none !important; page-break-after: always !important; break-after: page !important; } .iaf-doc-river .iaf-form { font-size: 10.5px !important; line-height: 1.2 !important; } .iaf-doc-river .iaf-form table { margin-bottom: 5px !important; } .iaf-doc-river .iaf-form td, .iaf-doc-river .iaf-form th { padding-top: 2.5px !important; padding-bottom: 2.5px !important; }`,
  });

  const canSendToHO = !['REJECTED', 'HIRED', 'ON_HOLD'].includes(candidate.current_stage);

  const handleDownloadApplication = async () => {
    setIsDownloadingPdf(true);
    try {
      await downloadAndSaveCandidatePdf(candidate, 'application');
    } catch (err: unknown) {
      toast.error(extractError(err, 'Failed to download Application Form'));
    } finally {
      setIsDownloadingPdf(false);
    }
  };

  return (
    <div className="space-y-8 mt-2">

      {user?.role === 'LOCAL_HR' && !isReadOnly && canSendToHO && (
        <HandoverChecklist candidate={candidate} onUpdate={onUpdate} disabled={isReadOnly} navigateToStage={navigateToStage} />
      )}

      {/* Top Action Bar */}
      {!isEditing && (
        <div className="flex flex-col items-center gap-2 mb-8">
          <div className="flex flex-wrap justify-center items-center gap-4">
            <Button
              variant="secondary"
              onClick={() => handlePrint()}
              className="flex items-center gap-2 px-4 py-2 border border-slate-200 hover:bg-slate-50 text-slate-700 font-semibold text-sm rounded-sm shadow-sm transition-all duration-200"
            >
              <Printer className="w-4 h-4" /> Print Application
            </Button>

            <Button
              type="button"
              variant="secondary"
              onClick={() => void handleDownloadApplication()}
              isLoading={isDownloadingPdf}
              className="flex items-center gap-2 px-4 py-2 border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 font-semibold text-sm rounded-sm shadow-sm transition-all duration-200"
            >
              <Download className="w-4 h-4" /> Download Application
            </Button>

            {!isReadOnly && (
              <Button
                variant="secondary"
                onClick={() => setIsEditing(true)}
                className="flex items-center gap-2 px-4 py-2 bg-emerald-50 text-emerald-700 border border-emerald-300 hover:bg-emerald-100 font-bold text-sm rounded-sm shadow-sm transition-all duration-200"
              >
                <Pencil className="w-4 h-4" /> Edit Application
              </Button>
            )}

            {(user?.role === 'HO_HR' || user?.role === 'ADMIN') && navigateToStage && (
              <Button
                variant="secondary"
                onClick={() => navigateToStage('BACKGROUND_VERIFICATION')}
                className="flex items-center gap-2 px-4 py-2 bg-indigo-50 text-indigo-700 border border-indigo-200 hover:bg-indigo-100 font-semibold text-sm rounded-sm shadow-sm transition-all duration-200"
              >
                <Pencil className="w-4 h-4" /> Edit Background Verification
              </Button>
            )}

            {user?.role === 'LOCAL_HR' && !isReadOnly && canSendToHO && (
              <Button
                id="send-to-ho"
                variant="primary"
                onClick={() => setShowConfirmModal(true)}
                disabled={!handoverReady}
                title={handoverReady ? undefined : 'Complete both handover checks above first'}
                className="flex items-center gap-2 px-5 py-2 font-semibold text-sm rounded-sm shadow-sm"
              >
                <Send className="w-4 h-4" /> Send to Head Office
              </Button>
            )}
            {user?.role === 'LOCAL_HR' && isReadOnly && (
              <span className="inline-flex items-center gap-2 rounded-lg border border-info/20 bg-info/5 px-3 py-2 text-sm font-medium text-info">
                <Send className="w-4 h-4" /> Already sent to Head Office
              </span>
            )}
          </div>
          {user?.role === 'LOCAL_HR' && !isReadOnly && canSendToHO && !handoverReady && (
            <p className="flex items-center gap-1.5 text-xs font-medium text-warning">
              <ShieldAlert className="w-3.5 h-3.5" />
              Cannot send to Head Office until both checklist items above are marked complete.
            </p>
          )}
        </div>
      )}

      {isEditing ? (
        <div className="iaf-screen-wrap">
          <div className="w-[210mm] mx-auto">
            <EditableApplicationFormDocument
              candidate={candidate}
              onSave={handleSaveApplication}
              onCancel={() => setIsEditing(false)}
              isSaving={isSaving}
            />
          </div>
        </div>
      ) : (
        <div className="iaf-screen-wrap">
          <div ref={printRef} className="w-[210mm] mx-auto">
            <HoReviewPacket
              key={candidate.id}
              candidate={candidate}
              evaluations={evals}
              includeCss={false}
              includeSalaryProposal={false}
              onEditBg={navigateToStage ? () => navigateToStage('BACKGROUND_VERIFICATION') : undefined}
            />
          </div>
        </div>
      )}

      <Modal isOpen={showConfirmModal} onClose={() => setShowConfirmModal(false)} title="Send to Head Office HR" size="md">
        <div className="p-6">
          <div className="w-16 h-16 bg-primary/10 rounded-full flex items-center justify-center mb-6 mx-auto">
            <Send className="w-8 h-8 text-primary" />
          </div>
          <h3 className="text-xl font-bold text-center text-foreground mb-2">Final Submission</h3>
          <p className="text-center text-muted-foreground mb-8">
            You are about to send <strong>{candidate.full_name}</strong> to Head Office HR for final review.
            <br/><br/>
            <strong>This hands ownership to Head Office and locks branch edits. The application and history remain available for review; contact Head Office if a correction is required.</strong>
          </p>
          <div className="flex gap-3 justify-center">
            <Button variant="secondary" onClick={() => setShowConfirmModal(false)}>Cancel</Button>
            <Button variant="primary" onClick={handleSendToHO} isLoading={isSending}>
              Send {candidate.full_name} to Head Office
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
