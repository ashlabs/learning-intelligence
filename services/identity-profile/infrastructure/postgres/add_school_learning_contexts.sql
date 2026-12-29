-- Add class linkage to existing development databases; no data is deleted.
BEGIN;
ALTER TABLE identity_profile.learning_contexts
    ADD COLUMN IF NOT EXISTS school_class_id uuid
    REFERENCES identity_profile.school_classes(class_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_learning_context_class_learner
    ON identity_profile.learning_contexts (school_class_id, learner_id);
COMMIT;
