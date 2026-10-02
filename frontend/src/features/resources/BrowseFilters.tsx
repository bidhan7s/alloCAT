import { useState, type FormEvent } from "react";
import { CATEGORY_OPTIONS, FEATURE_OPTIONS, categoryLabel, featureLabel } from "./options";
import { earliestStartValue, latestStartValue, validateTimeWindow } from "./time";

function localTime(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

export function BrowseFilters({ params, apply }: {
  params: URLSearchParams;
  apply: (next: URLSearchParams) => void;
}) {
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);
  const category = params.get("category") ?? "";
  const features = (params.get("features") ?? "").split(",").filter(Boolean);
  const categories: { value: string; label: string }[] = CATEGORY_OPTIONS.map(option => ({ value: option.value, label: option.label }));
  if (category && !categories.some(option => option.value === category)) {
    categories.push({ value: category, label: categoryLabel(category) });
  }
  const featureOptions: { value: string; label: string }[] = FEATURE_OPTIONS.map(option => ({ value: option.value, label: option.label }));
  for (const feature of features) {
    if (!featureOptions.some(option => option.value === feature)) {
      featureOptions.push({ value: feature, label: featureLabel(feature) });
    }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const startTime = String(fields.get("startTime") ?? "");
    const endTime = String(fields.get("endTime") ?? "");
    const timeError = validateTimeWindow({ startTime, endTime });
    if (timeError) { setError(timeError); return; }
    const next = new URLSearchParams();
    for (const name of ["category", "minCapacity", "equipmentType"]) {
      const value = String(fields.get(name) ?? "").trim();
      if (value) next.set(name, value);
    }
    const selectedFeatures = fields.getAll("features").map(String);
    if (selectedFeatures.length) next.set("features", selectedFeatures.join(","));
    if (startTime && endTime) {
      next.set("startTime", new Date(startTime).toISOString());
      next.set("endTime", new Date(endTime).toISOString());
      next.set("availableOnly", String(fields.get("availableOnly")));
    }
    if (params.has("pageSize")) next.set("pageSize", params.get("pageSize")!);
    setError("");
    apply(next);
  }
  return <form className="filter-card" aria-label="Filter resources" onSubmit={submit}>
    <div className="filter-card-heading"><div><h2>Filters</h2><p>Choose filters, then apply them to the catalog.</p></div>
      <button className="button secondary-button filter-toggle" type="button" aria-expanded={open} aria-controls="browse-filter-fields" onClick={() => setOpen(value => !value)}>Filters</button>
    </div>
    <div id="browse-filter-fields" className={`filter-fields ${open ? "open" : ""}`}>
      <fieldset className="filter-group"><legend>Category</legend><label className="sr-only" htmlFor="browse-category">Category</label>
        <select id="browse-category" name="category" defaultValue={category}><option value="">All categories</option>
          {categories.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select></fieldset>
      <fieldset className="filter-group"><legend>Minimum capacity</legend><label className="sr-only" htmlFor="browse-capacity">Minimum capacity</label>
        <input id="browse-capacity" name="minCapacity" type="number" min="1" step="1" defaultValue={params.get("minCapacity") ?? ""} />
        <p className="field-hint">Rooms only. Equipment is excluded when set.</p></fieldset>
      <fieldset className="filter-group"><legend>Equipment type</legend><label className="sr-only" htmlFor="browse-equipment">Equipment type</label>
        <input id="browse-equipment" name="equipmentType" maxLength={40} defaultValue={params.get("equipmentType") ?? ""} placeholder="e.g. camera" /></fieldset>
      <fieldset className="filter-group feature-group"><legend>Features</legend><div className="feature-options">
        {featureOptions.map(option => <label className="check-option" key={option.value}>
          <input name="features" type="checkbox" value={option.value} defaultChecked={features.includes(option.value)} /><span>{option.label}</span>
        </label>)}</div></fieldset>
      <fieldset className="filter-group time-group"><legend>Availability</legend><p className="field-hint">Times are in your local timezone. Leave both blank to browse.</p>
        <div className="time-fields"><label>Start<input name="startTime" type="datetime-local" min={earliestStartValue()} max={latestStartValue()} step="900" defaultValue={localTime(params.get("startTime"))} /></label>
          <label>End<input name="endTime" type="datetime-local" min={earliestStartValue()} step="900" defaultValue={localTime(params.get("endTime"))} /></label></div>
        <label htmlFor="browse-availability">Show</label><select id="browse-availability" name="availableOnly" defaultValue={params.get("availableOnly") ?? "true"}>
          <option value="true">Available for the selected time</option><option value="false">All matching resources</option></select>
      </fieldset>
      {error && <p role="alert" className="field-error">{error}</p>}
      <div className="filter-actions gap-3 flex-wrap"><button className="button secondary-button" type="submit">Apply filters</button>
        <button className="button secondary-button" type="button" onClick={event => {
          event.currentTarget.form?.reset(); setError(""); apply(new URLSearchParams());
        }}>Clear filters</button></div>
    </div>
  </form>;
}
