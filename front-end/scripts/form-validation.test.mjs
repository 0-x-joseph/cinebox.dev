import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import ts from "typescript";

const source = readFileSync(new URL("../lib/form-validation.ts", import.meta.url), "utf8");
const js = ts
  .transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  })
  .outputText.replace('"zod"', JSON.stringify(import.meta.resolve("zod")));
const schemas = await import(`data:text/javascript;base64,${Buffer.from(js).toString("base64")}`);
const registration = {
  username: "alice",
  email: "alice@example.com",
  password: "Uncommon-film-42!",
  confirmPassword: "Uncommon-film-42!",
};

test("registration matches Unicode usernames and DRF whitespace normalization", () => {
  const result = schemas.registrationFormSchema.parse({
    ...registration,
    username: " عبد+é_42 ",
    password: " Uncommon-film-42! ",
    confirmPassword: "Uncommon-film-42!",
  });
  assert.equal(result.username, "عبد+é_42");
  assert.equal(result.password, result.confirmPassword);
  for (const username of ["a b", "a!", "a".repeat(151)]) {
    assert.equal(
      schemas.registrationFormSchema.safeParse({ ...registration, username }).success,
      false,
    );
  }
});

test("login/signup allow long passwords while reset/change enforce 128", () => {
  const password = "x".repeat(129);
  assert.equal(schemas.loginFormSchema.safeParse({ username: "alice", password }).success, true);
  assert.equal(
    schemas.registrationFormSchema.safeParse({
      ...registration,
      password,
      confirmPassword: password,
    }).success,
    true,
  );
  assert.equal(
    schemas.resetPasswordFormSchema.safeParse({ password, confirmPassword: password }).success,
    false,
  );
  assert.equal(
    schemas.changePasswordFormSchema.safeParse({
      old_password: password,
      new_password1: registration.password,
      new_password2: registration.password,
    }).success,
    false,
  );
});

test("new password errors identify short, numeric and mismatched values", () => {
  for (const password of ["short", "123456789", "١٢٣٤٥٦٧٨"]) {
    assert.equal(
      schemas.registrationFormSchema.safeParse({
        ...registration,
        password,
        confirmPassword: password,
      }).success,
      false,
    );
  }
  const result = schemas.resetPasswordFormSchema.safeParse({
    password: registration.password,
    confirmPassword: "Different-film-42!",
  });
  assert.equal(result.success, false);
  assert.deepEqual(schemas.zodFieldErrors(result.error), {
    confirmPassword: "Your passwords need to match.",
  });
});

test("profile PATCH trims changed fields and ignores read-only email", () => {
  assert.deepEqual(
    schemas.profileUpdateSchema.parse({ display_name: " Alice ", email: "ignored" }),
    { display_name: "Alice" },
  );
  assert.deepEqual(schemas.profileUpdateSchema.parse({ is_private: true }), { is_private: true });
  assert.deepEqual(schemas.profileUpdateSchema.parse({}), {});
  assert.equal(schemas.profileUpdateSchema.safeParse({ bio: " " }).success, false);
  assert.equal(schemas.profileUpdateSchema.safeParse({ bio: "a".repeat(501) }).success, true);
  assert.equal(schemas.profileUpdateSchema.safeParse({ timezone: "a".repeat(51) }).success, false);
});

test("email accepts Django formats and rejects malformed addresses", () => {
  for (const email of [
    '"quoted..local"@example.com',
    "a@localhost",
    "a@[127.0.0.1]",
    "a@[::1]",
    "a@例え.テスト",
    "a+b@example.com",
  ]) {
    assert.equal(schemas.emailFormSchema.safeParse({ email }).success, true, email);
  }
  for (const email of [
    "a..b@example.com",
    "a@-example.com",
    "a@[999.0.0.1]",
    "a@",
    "a@b.c",
    "a".repeat(321) + "@example.com",
  ]) {
    assert.equal(schemas.emailFormSchema.safeParse({ email }).success, false, email);
  }
});

test("MFA supports recovery codes; authenticator actions require six digits", () => {
  assert.deepEqual(schemas.mfaFormSchema.parse({ code: " abcd-1234 " }), { code: "abcd-1234" });
  assert.equal(schemas.mfaFormSchema.safeParse({ code: "1234567890" }).success, false);
  assert.equal(schemas.authenticatorFormSchema.safeParse({ code: "abcdef" }).success, false);
  assert.deepEqual(schemas.authenticatorFormSchema.parse({ code: " 123456 " }), { code: "123456" });
  assert.deepEqual(schemas.passkeyLoginFormSchema.parse({ username: " " }), { username: "" });
  assert.deepEqual(schemas.passkeyNameFormSchema.parse({ name: " " }), { name: "My passkey" });
});

test("profile names are normalized, optional in PATCH, and allow clearing", () => {
  assert.deepEqual(
    schemas.profileUpdateSchema.parse({ first_name: " Alice ", last_name: " Cinema " }),
    { first_name: "Alice", last_name: "Cinema" },
  );
  assert.deepEqual(schemas.profileUpdateSchema.parse({ first_name: "", last_name: "" }), {
    first_name: "",
    last_name: "",
  });
  assert.deepEqual(schemas.profileUpdateSchema.parse({}), {});
  for (const key of ["first_name", "last_name"]) {
    assert.equal(schemas.profileUpdateSchema.safeParse({ [key]: "x".repeat(151) }).success, false);
  }
});
