import { useState } from 'react';

interface PasswordInputProps {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  required?: boolean;
}

export function PasswordInput({ value, onChange, placeholder, required }: PasswordInputProps) {
  const [show, setShow] = useState(false);
  const weak = value.length > 0 && value.length < 10;
  return (
    <div className="password-input">
      <input type={show ? 'text' : 'password'} value={value} placeholder={placeholder} required={required}
        onChange={(e) => onChange(e.target.value)} />
      <button type="button" onClick={() => setShow(!show)}>{show ? 'Hide' : 'Show'}</button>
      {weak && <span>At least 10 characters</span>}
      <p>Use a phrase you'll remember.</p>
    </div>
  );
}
