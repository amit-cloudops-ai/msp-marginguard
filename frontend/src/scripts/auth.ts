import { AuthenticationDetails, CognitoUser, CognitoUserPool, type CognitoUserSession } from "amazon-cognito-identity-js";

const poolId = import.meta.env.PUBLIC_COGNITO_USER_POOL_ID || "";
const clientId = import.meta.env.PUBLIC_COGNITO_CLIENT_ID || "";
const pool = new CognitoUserPool({ UserPoolId: poolId, ClientId: clientId });

function configured() {
  if (!poolId || !clientId) throw new Error("Authentication is not configured. Set the Cognito public build variables.");
}

function userFor(username: string) {
  return new CognitoUser({ Username: username, Pool: pool });
}

export function signIn(username: string, password: string): Promise<CognitoUserSession> {
  configured();
  return new Promise((resolve, reject) => {
    const user = userFor(username.trim().toLowerCase());
    user.authenticateUser(new AuthenticationDetails({ Username: username.trim(), Password: password }), {
      onSuccess: resolve,
      onFailure: (error) => reject(new Error(error.message || "Unable to sign in.")),
      newPasswordRequired: () => reject(new Error("Your account requires a password reset. Ask your organisation administrator to complete the Cognito password reset.")),
      totpRequired: () => reject(new Error("Multi-factor authentication is required but this sign-in screen does not yet support the configured challenge. Contact your administrator.")),
      mfaRequired: () => reject(new Error("A multi-factor challenge is required. Contact your administrator.")),
    });
  });
}

export function currentSession(): Promise<CognitoUserSession | null> {
  configured();
  const user = pool.getCurrentUser();
  if (!user) return Promise.resolve(null);
  return new Promise((resolve) => {
    user.getSession((error: Error | null, session: CognitoUserSession | null) => {
      if (error || !session || !session.isValid()) resolve(null);
      else resolve(session);
    });
  });
}

export async function accessToken(): Promise<string> {
  const session = await currentSession();
  if (!session) throw new Error("Your session has expired. Sign in again.");
  return session.getAccessToken().getJwtToken();
}

export function signOut() {
  pool.getCurrentUser()?.signOut();
}

export function signedInEmail(): string {
  return pool.getCurrentUser()?.getUsername() || "Operator";
}
