# CPAA – Configurable Personal AI Agent

## Description

CPAA (Configurable Personal AI Agent) is a personal productivity assistant that connects with daily tools such as **Gmail, Google Calendar, Google Meet, and Slack**.
It helps manage **tasks, reminders, and to-do lists** by automatically extracting action items from emails, meetings, and chats.
The agent is **configurable**, allowing users to set custom rules and workflows to suit their individual needs.

---

## Features

* **Integrations**

  * Gmail → Convert important emails into tasks
  * Google Calendar → Sync deadlines and meeting reminders
  * Google Meet → Capture meeting notes and auto-generate tasks
  * Slack → Turn messages into to-do items

* **Task Management**

  * Unified to-do list from multiple sources
  * Automatic reminders and smart notifications
  * Prioritization of tasks based on rules

* **Configurable Agent**

  * Rule-based task creation (e.g., mark `urgent` emails as high priority)
  * Easy integration with future platforms

---

## Architecture

![CPAA Architecture](./images/CPAA.png)

---

## LLM Operating Modes (4 Providers)

CPAA supports four selectable intelligence backends via `MODEL_PROVIDER`:

1. **Option 1: AWS Bedrock** (`MODEL_PROVIDER=bedrock`)
   - Uses `BedrockModel` from Strands Agents SDK with bounded retries and timeouts.
   - Recommended models: `apac.amazon.nova-pro-v1:0` (for `ap-south-1` Mumbai / APAC) or `amazon.nova-pro-v1:0` (US/Global), or Claude models on Bedrock.
   - Authenticates via standard AWS IAM credentials (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`) or EC2 IAM Instance Profiles.

2. **Option 2: Google Gemini** (`MODEL_PROVIDER=google`)
   - Uses `GeminiModel` from Strands Agents SDK.
   - Default model: `gemini-2.5-flash` (or `gemini-1.5-flash`).
   - Authenticates via Google AI Studio API key (`GEMINI_API_KEY`).

3. **Option 3: Anthropic Claude** (`MODEL_PROVIDER=claude`)
   - Uses `AnthropicModel` from Strands Agents SDK.
   - Default model: `claude-3-5-sonnet-20241022` (or `claude-3-5-haiku-20241022`).
   - Authenticates via Anthropic API key (`ANTHROPIC_API_KEY`).

4. **Option 4: OpenAI** (`MODEL_PROVIDER=openai`)
   - Uses `OpenAIModel` from Strands Agents SDK.
   - Default model: `gpt-4o` (or `gpt-4o-mini`).
   - Authenticates via OpenAI API key (`OPENAI_API_KEY`).

---

## Deployment on AWS

CPAA is containerized using Docker Compose and automated for deployment on an **AWS EC2** instance:
* **Gateway**: Nginx reverse proxy routing web traffic and webhook traffic
* **Backend**: FastAPI running on Python 3.12 (`cpaa-backend`)
* **Frontend**: Next.js production build (`cpaa-frontend`)
* **Automated CI/CD**: GitHub Actions workflow deploying to AWS EC2 via SSH (`.github/workflows/deploy.yml`)
* **Session Persistence**: Local file session storage or AWS S3 bucket (`S3SessionManager`)
