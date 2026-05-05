import json
from channels.generic.websocket import AsyncWebsocketConsumer


class SchoolConsumer(AsyncWebsocketConsumer):
    """
    One WebSocket connection per browser tab.
    Groups:  school_{code}_all      — everyone in the school
             school_{code}_teacher  — teachers only
             school_{code}_admin    — admins only
             school_{code}_parent   — parents only
    """

    async def connect(self):
        session = self.scope.get('session', {})
        self.school_code = session.get('school_code', '')
        self.role = session.get('user_role', 'guest')

        if not self.school_code:
            await self.close()
            return

        # Join school-wide group and role-specific group
        self.groups = [
            f"school_{self.school_code}_all",
            f"school_{self.school_code}_{self.role}",
        ]
        for group in self.groups:
            await self.channel_layer.group_add(group, self.channel_name)

        await self.accept()

        # Send current live state immediately on connect
        from home.live_engine import get_live_state
        state = get_live_state(self.school_code)
        await self.send(json.dumps({'event': 'LIVE_STATE', **state}))

    async def disconnect(self, code):
        for group in getattr(self, 'groups', []):
            await self.channel_layer.group_discard(group, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        # Client can request a fresh state ping
        try:
            data = json.loads(text_data or '{}')
            if data.get('type') == 'ping':
                from home.live_engine import get_live_state
                state = get_live_state(self.school_code)
                await self.send(json.dumps({'event': 'LIVE_STATE', **state}))
        except Exception:
            pass

    # Called by channel_layer.group_send — routes to correct handler
    async def school_event(self, event):
        await self.send(json.dumps(event['payload']))
