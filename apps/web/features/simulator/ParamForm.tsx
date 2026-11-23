"use client";
import { Field, Input } from "@/components/ui";
import type { DomainParam } from "./types";

/** One control per domain parameter, generated from the domain's declared schema (type, bounds, unit, description). */
export function ParamForm({
  params, values, errors, onChange, disabled,
}: {
  params: DomainParam[];
  values: Record<string, string>;
  errors: Record<string, string>;
  onChange: (name: string, v: string) => void;
  disabled?: boolean;
}) {
  if (!params.length) return <p className="text-sm text-muted">This domain declares no parameters.</p>;
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {params.map((p) => {
        const range = p.min !== null || p.max !== null ? ` Range ${p.min ?? "-inf"} to ${p.max ?? "inf"}.` : "";
        const hint = `${p.description}${range}`.trim();
        const label = `${p.name}${p.unit ? ` (${p.unit})` : ""}`;
        return (
          <Field key={p.name} label={label} hint={hint || undefined} error={errors[p.name]}>
            {(ids) =>
              p.type === "bool" ? (
                <select {...ids} disabled={disabled} value={values[p.name] ?? "false"} onChange={(e) => onChange(p.name, e.target.value)}
                  className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text">
                  <option value="true">true</option>
                  <option value="false">false</option>
                </select>
              ) : (
                <Input
                  {...ids}
                  disabled={disabled}
                  value={values[p.name] ?? ""}
                  onChange={(e) => onChange(p.name, e.target.value)}
                  inputMode={p.type === "str" ? "text" : "decimal"}
                  autoComplete="off"
                />
              )
            }
          </Field>
        );
      })}
    </div>
  );
}
