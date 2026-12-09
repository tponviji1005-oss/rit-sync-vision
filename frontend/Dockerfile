FROM node:22-alpine

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .

EXPOSE 3000

# Vite dev server, reachable from outside the container on the port compose publishes
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "3000"]
