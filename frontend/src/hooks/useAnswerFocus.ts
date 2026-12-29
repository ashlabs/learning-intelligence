import { useEffect, useRef } from 'react'

// Wait until a fresh presentation (or a retryable graded response) has an
// enabled answer control. Do not steal focus during unrelated tutor updates.
export function useAnswerFocus(
  presentationId: string | undefined,
  attemptId: string | undefined,
  disabled: boolean,
) {
  const input = useRef<HTMLInputElement>(null)
  const focused = useRef<{ presentationId: string; attemptId: string | undefined } | null>(null)

  useEffect(() => {
    if (!presentationId || disabled || !input.current) return
    if (
      focused.current?.presentationId === presentationId &&
      focused.current.attemptId === attemptId
    ) return

    input.current.focus()
    focused.current = { presentationId, attemptId }
  }, [presentationId, attemptId, disabled])

  return input
}
