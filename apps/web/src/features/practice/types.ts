export interface Question {
  id: string; lesson_id: string | null; kind: 'mcq' | 'short'; stem: string; options: string[] | null;
}
export interface LecturerQuestion extends Question {
  source: { material_id: string; material_title: string; version_id: string; page_index: number; page_label: string | null; is_current: boolean } | null;
  answer_key: string; explanation: string; origin: 'lecturer' | 'ai'; status: 'draft' | 'approved' | 'published' | 'retired'; supersedes_id: string | null;
}
export interface StudentQuestion extends Question {
  my_attempts: number; my_last_correct: boolean | null;
  /** UX7: the caller's own latest attempt and when the question is due for review. */
  my_last?: { is_correct: boolean | null; submitted_at: string } | null; review_due_at?: string | null;
}
export type ReportReason = 'wrong_key' | 'unclear' | 'off_topic' | 'other';
export interface PracticeReport { id: string; question_id: string; stem: string; reason: ReportReason; note: string | null; student_name: string; created_at: string; resolved_at: string | null }
export interface QuestionBody {
  kind: 'mcq' | 'short'; stem: string; options: string[] | null; answer_key: string; explanation: string; lesson_id: string | null;
}
/** Source passage of an AI-drafted question; null unless the student may open that version now (RV45). */
export interface PracticeSource { version_id: string; material_title: string; page_index: number; page_label: string | null; char_start: number; char_end: number }
export interface AttemptResult { attempt_id: string; is_correct: boolean | null; answer_key: string; explanation: string; submitted_at: string; source?: PracticeSource | null }
