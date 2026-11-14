import { z } from "zod";

const username = z
  .string()
  .trim()
  .min(1, "Enter your username.")
  .max(150, "Username must be 150 characters or fewer.")
  .regex(/^[\p{L}\p{N}_@.+-]+$/u, "Use letters, numbers, or @ . + - _ only.");
// Django EmailValidator accepts quoted local parts, localhost and IP literals.
// Keep uniqueness, common-password and user-similarity checks on the server.
function djangoEmail(value: string) {
  const at = value.lastIndexOf("@");
  if (at < 1) return false;
  const local = value.slice(0, at);
  const domain = value.slice(at + 1);
  const localPattern =
    /^(?:[-!#$%&'*+/=?^_`{}|~0-9A-Z]+(?:\.[-!#$%&'*+/=?^_`{}|~0-9A-Z]+)*|"(?:[\x01-\x08\x0b\x0c\x0e-\x1f!#-\[\]-\x7f]|\\[\x01-\x09\x0b\x0c\x0e-\x7f])*")$/i;
  if (!localPattern.test(local)) return false;
  if (domain === "localhost") return true;
  if (domain.startsWith("[") && domain.endsWith("]")) {
    const address = domain.slice(1, -1);
    if (/^\d+\.\d+\.\d+\.\d+$/.test(address)) {
      return address
        .split(".")
        .every((part) => /^(0|[1-9]\d{0,2})$/.test(part) && Number(part) <= 255);
    }
    try {
      return address.includes(":") && new URL(`http://${domain}`).hostname.startsWith("[");
    } catch {
      return false;
    }
  }
  return /^[a-z\u00a1-\uffff0-9](?:[a-z\u00a1-\uffff0-9-]{0,61}[a-z\u00a1-\uffff0-9])?(?:\.(?!-)[a-z\u00a1-\uffff0-9-]{1,63}(?<!-))*\.(?!-)(?:[a-z\u00a1-\uffff-]{2,63}|xn--[a-z0-9]{1,59})(?<!-)$/i.test(
    domain,
  );
}
const email = z
  .string()
  .trim()
  .min(1, "Enter your email address.")
  .max(320, "Email address must be 320 characters or fewer.")
  .refine(djangoEmail, "Enter a valid email address.");
// The deployed DRF CharFields trim whitespace, including passwords.
const loginPassword = z.string().trim().min(1, "Enter your password.");
const newPassword = z
  .string()
  .trim()
  .min(8, "Password must be at least 8 characters.")
  .refine((value) => !/^\p{Decimal_Number}+$/u.test(value), "Password cannot be entirely numeric.");
const resetPassword = newPassword.max(128, "Password must be 128 characters or fewer.");
const confirmation = z.string().trim().min(1, "Confirm your password.");

export const loginFormSchema = z.object({
  username: z.string().trim().min(1, "Enter your username."),
  password: loginPassword,
});

export const registrationFormSchema = z
  .object({
    username,
    email,
    password: newPassword,
    confirmPassword: confirmation,
  })
  .refine((value) => value.password === value.confirmPassword, {
    path: ["confirmPassword"],
    message: "Your passwords need to match.",
  });

export const emailFormSchema = z.object({ email });

export const resetPasswordFormSchema = z
  .object({
    password: resetPassword,
    confirmPassword: confirmation.max(128, "Password must be 128 characters or fewer."),
  })
  .refine((value) => value.password === value.confirmPassword, {
    path: ["confirmPassword"],
    message: "Your passwords need to match.",
  });

export const mfaFormSchema = z.object({
  code: z
    .string()
    .trim()
    .min(1, "Enter your authenticator or recovery code.")
    .max(9, "Code must be 9 characters or fewer."),
});

export const changePasswordFormSchema = z
  .object({
    old_password: loginPassword.max(128, "Password must be 128 characters or fewer."),
    new_password1: resetPassword,
    new_password2: confirmation.max(128, "Password must be 128 characters or fewer."),
  })
  .refine((value) => value.new_password1 === value.new_password2, {
    path: ["new_password2"],
    message: "Passwords do not match.",
  });

export const profileFieldSchema = z.object({
  first_name: z.string().trim().max(150, "First name must be 150 characters or fewer."),
  last_name: z.string().trim().max(150, "Last name must be 150 characters or fewer."),
  display_name: z.string().trim().max(50, "Display name must be 50 characters or fewer."),
  username,
  bio: z.string().trim().min(1, "Enter a bio."),
  timezone: z
    .string()
    .trim()
    .min(1, "Choose a timezone.")
    .max(50, "Timezone must be 50 characters or fewer."),
  language: z.string().trim().min(1).max(10),
  is_private: z.boolean(),
});

// PATCH only validates fields being changed; old/hidden values must not block saves.
export const profileUpdateSchema = profileFieldSchema.partial();
export const passkeyLoginFormSchema = z.object({ username: z.string().trim() });
export const authenticatorFormSchema = z.object({
  code: z
    .string()
    .trim()
    .regex(/^\d{6}$/, "Enter the 6-digit authenticator code."),
});
export const passkeyNameFormSchema = z.object({
  name: z
    .string()
    .trim()
    .transform((value) => value || "My passkey"),
});

export type FormFieldErrors = Record<string, string>;

export function zodFieldErrors(error: z.ZodError): FormFieldErrors {
  const errors: FormFieldErrors = {};
  for (const issue of error.issues) {
    const field = issue.path[0];
    if (typeof field === "string" && !errors[field]) errors[field] = issue.message;
  }
  return errors;
}
