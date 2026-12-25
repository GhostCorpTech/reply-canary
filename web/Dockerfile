FROM node:24-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.30-alpine-slim
# The tag lags behind Alpine security fixes.
RUN apk upgrade --no-cache
COPY nginx.conf headers.conf /etc/nginx/
COPY --from=build /web/dist /usr/share/nginx/html
USER 101
ENTRYPOINT ["nginx", "-g", "daemon off;"]
CMD []
