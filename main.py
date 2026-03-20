from astrbot.api.star import Context, Star


class ReportPlugin(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    async def initialize(self):
        pass

    async def terminate(self):
        pass
