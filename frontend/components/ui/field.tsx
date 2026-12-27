import { useId } from "react";

type Props = {
  label: string;
  hint?: string;
  children: (props: { id: string; "aria-describedby"?: string }) => React.ReactNode;
};

/** A label, its field and a hint, connected for screen readers. */
export function Field({ label, hint, children }: Props) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-2 block font-medium">
        {label}
      </label>
      {children({ id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && (
        <p id={`${id}-hint`} className="mt-2 text-muted-foreground">
          {hint}
        </p>
      )}
    </div>
  );
}
