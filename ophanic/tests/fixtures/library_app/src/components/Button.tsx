// SPDX-License-Identifier: MIT
import React from 'react';

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  /** what it says */
  label: string;
  variant?: 'primary' | 'ghost';
  size?: 'sm' | 'md'
  onPress: (e: { x: number }) => void
}

/**
 * The one button: primary or ghost. Use it everywhere.
 * @param label the text
 */
export function Button({ label, variant = 'primary', size, onPress, ...rest }: ButtonProps) {
  return (
    <button className={`btn btn-${variant}`} onClick={() => onPress({ x: 1 })} {...rest}>
      {label}
    </button>
  );
}
