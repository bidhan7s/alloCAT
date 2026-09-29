export const CATEGORY_OPTIONS = [
  { value: "individual-study", label: "Individual study rooms" },
  { value: "group-study", label: "Group study rooms" },
  { value: "meeting-rooms", label: "Meeting rooms" },
  { value: "laptops", label: "Laptops" },
  { value: "projectors", label: "Projectors" },
  { value: "cameras", label: "Cameras" },
] as const;

export const FEATURE_OPTIONS = [
  { value: "accessible", label: "Accessible" },
  { value: "carrying case", label: "Carrying case" },
  { value: "charger", label: "Charger" },
  { value: "desk", label: "Desk" },
  { value: "display", label: "Display" },
  { value: "hdmi", label: "HDMI" },
  { value: "tripod", label: "Tripod" },
  { value: "whiteboard", label: "Whiteboard" },
  { value: "wi-fi", label: "Wi-Fi" },
] as const;

export function categoryLabel(value: string): string {
  return CATEGORY_OPTIONS.find((option) => option.value === value)?.label ?? titleCase(value);
}

export function featureLabel(value: string): string {
  return FEATURE_OPTIONS.find((option) => option.value === value)?.label ?? titleCase(value);
}

function titleCase(value: string): string {
  return value
    .replaceAll(/[-_]/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}
