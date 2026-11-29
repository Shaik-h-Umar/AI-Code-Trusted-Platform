import { HTMLAttributes, forwardRef } from 'react';
import { cn } from '@/utils/cn';

interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  variant?: 'default' | 'success' | 'warning' | 'error' | 'critical' | 'info' | 'neutral';
}

export const Badge = forwardRef<HTMLSpanElement, BadgeProps>(
  ({ className, variant = 'default', children, ...props }, ref) => {
    const variantClasses = {
      default: 'bg-border-secondary text-text-secondary border border-border-secondary',
      success: 'bg-success/15 text-success border border-success/20',
      warning: 'bg-warning/15 text-warning border border-warning/20',
      error: 'bg-error/15 text-error border border-error/20',
      critical: 'bg-critical/15 text-critical border border-critical/20',
      info: 'bg-info/15 text-info border border-info/20',
      neutral: 'bg-border-secondary text-text-secondary border border-border-secondary',
    };

    return (
      <span
        ref={ref}
        className={cn(
          'inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium',
          variantClasses[variant],
          className
        )}
        {...props}
      >
        {children}
      </span>
    );
  }
);

Badge.displayName = 'Badge';