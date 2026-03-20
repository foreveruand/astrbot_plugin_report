"""
Webhook handler for astrbot_plugin_report.
Receives external messages and forwards to configured targets.
"""

import asyncio

import quart

from astrbot.api import AstrBotConfig, logger
from astrbot.api.star import Context, Star
from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

from .models import Report, Vertex, resolve_data_type


class ReportPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        self.server: quart.Quart | None = None
        self.shutdown_event: asyncio.Event | None = None

    async def initialize(self):
        """Start the independent HTTP server."""
        # Create Quart server
        self.server = quart.Quart(__name__)
        self.shutdown_event = asyncio.Event()

        # Get configuration
        port = self.config.get("port", 6199)
        route = self.config.get("route", "report")
        # Ensure route starts with /
        if not route.startswith("/"):
            route = f"/{route}"

        # Register route
        self.server.add_url_rule(
            route,
            view_func=self._handle_webhook,
            methods=["POST"],
        )

        # Start server in background
        asyncio.create_task(
            self.server.run_task(
                host="0.0.0.0",
                port=port,
                shutdown_trigger=self._shutdown_trigger,
            )
        )
        logger.info(
            f"ReportPlugin: Started HTTP server on port {port}, webhook at {route}"
        )

    async def _shutdown_trigger(self):
        """Wait for shutdown signal."""
        if self.shutdown_event:
            await self.shutdown_event.wait()

    async def _handle_webhook(self):
        """Handle incoming webhook requests."""
        try:
            # Parse JSON body
            try:
                raw_body = await quart.request.json
            except Exception as e:
                logger.warning(f"ReportPlugin: Failed to parse JSON body: {e}")
                return {"status": "error", "message": "Invalid JSON body"}, 400

            if not raw_body:
                logger.warning("ReportPlugin: Empty request body")
                return {"status": "error", "message": "Empty request body"}, 400

            logger.info(f"ReportPlugin: Received raw data: {raw_body}")

            # Token authentication
            token_header = quart.request.headers.get("x-vertex-token")
            token_body = raw_body.get("token")
            provided_token = token_header or token_body

            configured_token = self.config.get("token")
            if configured_token is not None:
                if provided_token != configured_token:
                    logger.warning(
                        "ReportPlugin: Authentication failed - invalid token"
                    )
                    return {"status": "error", "message": "Unauthorized"}, 401

            # Resolve data type and parse
            data_type = resolve_data_type(raw_body)
            logger.info(f"ReportPlugin: Resolved data type: {data_type}")

            if data_type == "vertex":
                data = Vertex(**raw_body)
            elif data_type == "report":
                data = Report(**raw_body)
            else:
                # Default to Report for unknown types
                data = Report(**raw_body)

            # Generate message using template
            template = self.config.get("template", "{title}\n{content}")
            title = data.title if data.title else ""
            content = data.content
            message = template.format(title=title, content=content)

            # Determine targets
            targets = []

            # Priority: send_to > send_to_group > default_targets
            if data.send_to:
                targets.extend(data.send_to)
            elif data.send_to_group:
                targets.extend(data.send_to_group)
            else:
                default_targets = self.config.get("default_targets", [])
                targets.extend(default_targets)

            if not targets:
                logger.warning("ReportPlugin: No targets configured")
                return {"status": "error", "message": "No targets configured"}, 400

            # Send message to each target
            sent_count = 0
            for target in targets:
                try:
                    message_chain = MessageChain(chain=[Plain(message)])
                    success = await self.context.send_message(
                        str(target), message_chain
                    )
                    if success:
                        sent_count += 1
                        logger.info(f"ReportPlugin: Message sent to {target}")
                    else:
                        logger.warning(
                            f"ReportPlugin: Failed to send to {target} - platform not found"
                        )
                except Exception as e:
                    logger.error(f"ReportPlugin: Error sending to {target}: {e}")

            if sent_count == 0:
                return {
                    "status": "error",
                    "message": "Failed to send to any target",
                }, 500

            logger.info(f"ReportPlugin: Successfully sent to {sent_count} target(s)")
            return {"status": "success", "sent_count": sent_count}

        except Exception as e:
            logger.error(f"ReportPlugin: Unexpected error: {e}")
            return {"status": "error", "message": str(e)}, 500

    async def terminate(self):
        """Stop the HTTP server when plugin is unloaded/disabled."""
        logger.info("ReportPlugin: Shutting down HTTP server...")
        if self.shutdown_event:
            self.shutdown_event.set()
        if self.server:
            try:
                await self.server.shutdown()
            except Exception as e:
                logger.warning(f"ReportPlugin: Error during server shutdown: {e}")
        logger.info("ReportPlugin: Terminated")
