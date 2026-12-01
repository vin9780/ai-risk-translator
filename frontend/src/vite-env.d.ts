/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_AUTH_ENABLED?: string;
  readonly VITE_COGNITO_AUTHORITY?: string;   // https://cognito-idp.<region>.amazonaws.com/<user pool id>
  readonly VITE_COGNITO_CLIENT_ID?: string;
  readonly VITE_COGNITO_DOMAIN?: string;      // https://<prefix>.auth.<region>.amazoncognito.com
}
