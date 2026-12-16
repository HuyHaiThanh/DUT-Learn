FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build
FROM nginx:1.28-alpine
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
ENTRYPOINT []
# Practice generation calls the LLM once per question (up to 5), and each call waits
# in the queue again: 5*(timeout+queue) + 30 s headroom. Reject invalid configuration.
CMD ["sh", "-ec", "export DUT_PRACTICE_PROXY_TIMEOUT_S=$(awk 'BEGIN { t=ENVIRON[\"DUT_LLM_TIMEOUT_S\"]; q=ENVIRON[\"DUT_LLM_QUEUE_WAIT_S\"]; if(t==\"\")t=90; if(q==\"\")q=30; if(t !~ /^[0-9]+([.][0-9]+)?$/ || q !~ /^[0-9]+([.][0-9]+)?$/)exit 1; print int(5*(t+q)+30)+1 }'); test -n \"$DUT_PRACTICE_PROXY_TIMEOUT_S\"; export DUT_PROXY_TIMEOUT_S=$(awk 'BEGIN { t=ENVIRON[\"DUT_LLM_TIMEOUT_S\"]; q=ENVIRON[\"DUT_LLM_QUEUE_WAIT_S\"]; if(t==\"\")t=90; if(q==\"\")q=30; if(t !~ /^[0-9]+([.][0-9]+)?$/ || q !~ /^[0-9]+([.][0-9]+)?$/)exit 1; print int(t+q+30)+1 }'); test -n \"$DUT_PROXY_TIMEOUT_S\"; exec /docker-entrypoint.sh nginx -g 'daemon off;'"]
