FROM node:22-alpine AS base
WORKDIR /srv
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund
COPY src ./src

FROM base AS test
COPY test ./test
CMD ["npm", "test"]

FROM base AS runtime
ENV NODE_ENV=production
USER node
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=3 \
  CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8000/health"]
# node directly, not npm, so that SIGTERM reaches the process.
CMD ["node", "--require", "./src/tracing.js", "src/server.js"]
