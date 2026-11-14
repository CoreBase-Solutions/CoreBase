import { useLanguage } from './language';
import { useEffect, useId, useRef, useState } from 'react';
import type { ReactNode } from 'react';

export function TableScroll({
  label,
  className,
  children,
}: {
  label: string;
  className?: string;
  children: ReactNode;
}) {
  const { t } = useLanguage();
  const ref = useRef<HTMLDivElement>(null);
  const hintId = useId();
  const [overflow, setOverflow] = useState(false);

  useEffect(() => {
    const viewport = ref.current;
    if (!viewport) return;
    const measure = () => setOverflow(viewport.scrollWidth > viewport.clientWidth);
    const observer = new ResizeObserver(measure);
    observer.observe(viewport);
    const table = viewport.querySelector('table');
    if (table) observer.observe(table);
    measure();
    return () => observer.disconnect();
  }, []);

  return (
    <>
      {overflow && (
        <p id={hintId} className="table-scroll-hint">
          {t('Scroll sideways to see more columns')}
        </p>
      )}
      <div
        ref={ref}
        className={className ? `table-scroll ${className}` : 'table-scroll'}
        role="region"
        aria-label={t(label)}
        aria-describedby={overflow ? hintId : undefined}
        tabIndex={overflow ? 0 : undefined}
      >
        {children}
      </div>
    </>
  );
}
