import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  currentUser: null as { getSession: (callback: (error: Error | null, session: any) => void) => void } | null,
  getSession: vi.fn(),
}));

vi.mock("amazon-cognito-identity-js", () => ({
  CognitoUserPool: class {
    getCurrentUser() {
      return mocks.currentUser;
    }
  },
  CognitoUser: class {},
  AuthenticationDetails: class {},
}));

function session(valid: boolean, token = "access-token") {
  return {
    isValid: () => valid,
    getAccessToken: () => ({ getJwtToken: () => token }),
  };
}

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("PUBLIC_COGNITO_USER_POOL_ID", "us-east-1_test");
  vi.stubEnv("PUBLIC_COGNITO_CLIENT_ID", "test-client");
  mocks.getSession.mockReset();
  mocks.currentUser = { getSession: mocks.getSession };
});

describe("Cognito session boundary", () => {
  it("returns null when no authenticated user exists", async () => {
    mocks.currentUser = null;
    const { currentSession } = await import("./auth");
    await expect(currentSession()).resolves.toBeNull();
  });

  it("rejects an expired or invalid session instead of returning its access token", async () => {
    mocks.getSession.mockImplementation((callback) => callback(null, session(false)));
    const { currentSession, accessToken } = await import("./auth");
    await expect(currentSession()).resolves.toBeNull();
    await expect(accessToken()).rejects.toThrow("Your session has expired. Sign in again.");
  });

  it("uses the fresh session returned by Cognito after its refresh flow", async () => {
    const refreshed = session(true, "refreshed-access-token");
    mocks.getSession.mockImplementation((callback) => callback(null, refreshed));
    const { accessToken } = await import("./auth");
    await expect(accessToken()).resolves.toBe("refreshed-access-token");
    expect(mocks.getSession).toHaveBeenCalledTimes(1);
  });

  it("fails closed when Cognito cannot retrieve the session", async () => {
    mocks.getSession.mockImplementation((callback) => callback(new Error("refresh failed"), null));
    const { currentSession, accessToken } = await import("./auth");
    await expect(currentSession()).resolves.toBeNull();
    await expect(accessToken()).rejects.toThrow("Your session has expired. Sign in again.");
  });
});
