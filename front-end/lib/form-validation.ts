import { z } from "zod";

const username = z
  .string()
  .trim()
  .min(1, "Enter your username.")
  .max(150, "Username must be 150 characters or fewer.");
const email = z
  .string()
  .trim()
  .min(1, "Enter your email address.")
  .email("Enter a valid email address.")
  .max(254, "Email address must be 254 characters or fewer.");
const loginPassword = z.string().min(1, "Enter your password.").max(128);
const newPassword = z
  .string()
  .min(8, "Password must be at least 8 characters.")
  .max(128, "Password must be 128 characters or fewer.");

export const loginFormSchema = z.object({
  username,
  password: loginPassword,
});

export const registrationFormSchema = z
  .object({
    username,
    email,
    password: newPassword,
    confirmPassword: z.string().min(1, "Confirm your password."),
  })
  .refine((value) => value.password === value.confirmPassword, {
    path: ["confirmPassword"],
    message: "Your passwords need to match.",
  });

export const emailFormSchema = z.object({ email });

export const resetPasswordFormSchema = z
  .object({
    password: newPassword,
    confirmPassword: z.string().min(1, "Confirm your password."),
  })
  .refine((value) => value.password === value.confirmPassword, {
    path: ["confirmPassword"],
    message: "Your passwords need to match.",
  });

export const mfaFormSchema = z.object({
  code: z.string().trim().min(1, "Enter your authenticator or recovery code."),
});

export const changePasswordFormSchema = z
  .object({
    old_password: z.string().min(1, "Enter your current password."),
    new_password1: newPassword,
    new_password2: z.string().min(1, "Confirm your new password."),
  })
  .refine((value) => value.new_password1 === value.new_password2, {
    path: ["new_password2"],
    message: "Passwords do not match.",
  });

export const profileFieldSchema = z.object({
  display_name: z.string().trim().max(50, "Display name must be 50 characters or fewer."),
  username,
  email,
  bio: z.string().max(500, "Bio must be 500 characters or fewer."),
  timezone: z.string().trim().min(1, "Choose a timezone.").max(100),
  language: z.string().trim().min(1).max(10),
  is_private: z.boolean(),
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
