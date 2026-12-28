import React, { forwardRef } from 'react';

type TextInputProps = {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
};

/** A text field that forwards its ref to the input. */
export const TextInput = forwardRef<HTMLInputElement, TextInputProps>((props, ref) => (
  <input ref={ref} value={props.value} placeholder={props.placeholder} onChange={(e) => props.onChange(e.target.value)} />
));
