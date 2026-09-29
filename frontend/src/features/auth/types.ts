export interface User {
  id: string;
  name: string;
  email: string;
  role: "student" | "administrator";
}

export interface Credentials { email: string; password: string }
export interface Registration extends Credentials { name: string }
export interface LoginResponse { accessToken: string; tokenType: "bearer"; expiresIn: number }
export type Field = "name" | "email" | "password" | "confirmPassword";
export type FieldErrors = Partial<Record<Field, string>>;
