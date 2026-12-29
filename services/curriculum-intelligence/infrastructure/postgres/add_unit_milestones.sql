-- Add educator-defined milestones to existing curriculum assignments.
-- Run against both the development and dedicated integration test databases.
BEGIN;
ALTER TABLE curriculum_intelligence.curriculum_associations
    ADD COLUMN IF NOT EXISTS unit_milestones jsonb NOT NULL DEFAULT '[]'::jsonb;
COMMIT;
