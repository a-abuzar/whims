import tkinter as tk
from typing import Optional

class DefinitionPopup:
    def __init__(self) -> None:
        self.window: Optional[tk.Toplevel] = None
        self.root = tk.Tk()
        self.root.withdraw() # Main background invisible root

    def show(self, word: str, definition: str, x: int, y: int) -> None:
        """Shows a modern, flat Tkinter popup."""
        if self.window:
            self.hide()

        self.window = tk.Toplevel(self.root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        
        # Modern Flat Dark Theme (Fluent Design inspired)
        bg_color = "#202020"
        fg_color = "#E0E0E0"
        border_color = "#404040"
        
        self.window.configure(bg=border_color)
        
        # Inner frame to simulate 1px border
        main_frame = tk.Frame(self.window, bg=bg_color, padx=16, pady=16)
        main_frame.pack(fill="both", expand=True, padx=1, pady=1)

        # Word Title
        lbl_word = tk.Label(
            main_frame,
            text=word,
            font=("Segoe UI Variable Display", 14, "bold"),
            bg=bg_color,
            fg="#FFFFFF",
            justify="left"
        )
        lbl_word.pack(anchor="w", pady=(0, 6))

        # Definition Body
        lbl_def = tk.Label(
            main_frame,
            text=definition,
            font=("Segoe UI", 11),
            bg=bg_color,
            fg=fg_color,
            justify="left",
            wraplength=350
        )
        lbl_def.pack(anchor="w")

        # Bindings to close
        self.window.bind("<FocusOut>", lambda e: self.hide())
        self.window.bind("<Escape>", lambda e: self.hide())
        main_frame.bind("<Button-1>", lambda e: self.hide())
        lbl_word.bind("<Button-1>", lambda e: self.hide())
        lbl_def.bind("<Button-1>", lambda e: self.hide())
        
        self.window.update_idletasks()
        
        # Position adjustments
        width = self.window.winfo_reqwidth()
        height = self.window.winfo_reqheight()
        screen_width = self.window.winfo_screenwidth()
        screen_height = self.window.winfo_screenheight()
        
        # Calculate padding to prevent clipping
        final_x = min(x + 10, screen_width - width - 10)
        final_y = min(y + 10, screen_height - height - 10)
        
        self.window.geometry(f"+{final_x}+{final_y}")
        self.window.focus_force()

    def hide(self) -> None:
        if self.window:
            self.window.destroy()
            self.window = None
