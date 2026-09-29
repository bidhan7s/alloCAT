import type { FieldErrors } from "./types";

export interface FormValues { name: string; email: string; password: string; confirmPassword: string }
const length = (value: string) => Array.from(value).length;

export function validate(values: FormValues, registering: boolean): FieldErrors {
  const errors: FieldErrors = {};
  const email = values.email.trim();
  if (registering) {
    if (!values.name.trim()) errors.name = "Enter your name.";
    else if (length(values.name.trim()) > 100) errors.name = "Name must be 100 characters or fewer.";
  }
  if (!email) errors.email = "Enter your email address.";
  else if (length(email) > 254) errors.email = "Email must be 254 characters or fewer.";
  else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/u.test(email)) errors.email = "Enter a valid email address.";
  if (!values.password) errors.password = registering ? "Enter a password." : "Enter your password.";
  else if (registering && length(values.password) < 15) errors.password = "Use at least 15 characters.";
  else if (length(values.password) > 128) errors.password = "Use 128 characters or fewer.";
  if (registering) {
    if (!values.confirmPassword) errors.confirmPassword = "Confirm your password.";
    else if (values.confirmPassword !== values.password) errors.confirmPassword = "Passwords do not match.";
  }
  return errors;
}
