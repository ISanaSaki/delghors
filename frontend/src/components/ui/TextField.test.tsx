import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { TextField } from './TextField.tsx'

describe('TextField', () => {
  it('connects its label and validation message accessibly', () => {
    render(<TextField error="این فیلد لازم است." label="نام کاربری" />)

    const input = screen.getByLabelText('نام کاربری')
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(input).toHaveAccessibleDescription('این فیلد لازم است.')
  })
})
