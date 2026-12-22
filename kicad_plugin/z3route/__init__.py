"""KiCad action plugin: z3route autorouter."""
import os

import pcbnew
import wx


class Z3Route(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = "z3route Autorouter"
        self.category = "Routing"
        self.description = "SAT-Routing mit Netzgewichten, Bögen, Isolation und Polygonen"
        self.show_toolbar_button = True
        self.icon_file_name = os.path.join(os.path.dirname(__file__), "icon.png")

    def Run(self):
        from .dialog import Dialog
        d = Dialog(wx.GetActiveWindow(), pcbnew.GetBoard())
        try:
            d.ShowModal()
        finally:
            d.Destroy()


Z3Route().register()
