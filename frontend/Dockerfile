# Frontend image for running the whole stack locally: build the React app, serve it with nginx,
# and forward /api to the backend (the same job CloudFront does on AWS, where the files live in S3).
FROM node:22-alpine AS build
WORKDIR /web
COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY . .
# Login settings are baked in at build time (they are public values, no secrets).
ARG VITE_AUTH_ENABLED=false
ARG VITE_COGNITO_AUTHORITY=""
ARG VITE_COGNITO_CLIENT_ID=""
ARG VITE_COGNITO_DOMAIN=""
ENV VITE_AUTH_ENABLED=$VITE_AUTH_ENABLED VITE_COGNITO_AUTHORITY=$VITE_COGNITO_AUTHORITY \
    VITE_COGNITO_CLIENT_ID=$VITE_COGNITO_CLIENT_ID VITE_COGNITO_DOMAIN=$VITE_COGNITO_DOMAIN
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 80
