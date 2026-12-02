import { forwardRef, InputHTMLAttributes } from 'react';
import { cn } from '@/utils/cn';

interface CheckboxProps extends InputHTMLAttributes<HTMLInputElement> {
  indeterminate?: boolean;
}

export const Checkbox = forwardRef<HTMLInputElement, CheckboxProps>(
  ({ className, indeterminate, disabled, ...props }, ref) => {
    const inputRef = ref as React.RefObject<HTMLInputElement>;

    // Handle indeterminate state
    if (indeterminate && inputRef.current) {
      inputRef.current.indeterminate = true;
    }

    return (
      <input
        ref={inputRef}
        type="checkbox"
        className={cn(
          'h-4 w-4 rounded border-border-primary text-accent-primary focus:ring-2 focus:ring-accent-primary focus:ring-offset-2 focus:ring-offset-bg-primary disabled:opacity-50 disabled:cursor-not-allowed transition-colors',
          'bg-bg-primary border border-border-primary checked:bg-accent-primary checked:border-accent-primary',
          className
        )}
        disabled={disabled}
        {...props}
      />
    );
  }
);

Checkbox.displayName = 'Checkbox';