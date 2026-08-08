import tkinter as tk
from typing import Optional

class DefinitionPopup:
    def __init__(self) -> None:
        self.root: Optional[tk.Tk] = None
        
    def show(self, word: str, definition: str, x: int, y: int) -> None:
        """Shows the borderless popup at the specified coordinates."""
        if self.root:
            self.hide()
            
        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        
        # UI/UX: Dark mode styling, smooth fonts, ample padding
        bg_color = "#1e1e1e"
        fg_color = "#e0e0e0"
        title_color = "#ffffff"
        font_title = ("Segoe UI", 12, "bold")
        font_body = ("Segoe UI", 10)
        
        self.root.configure(bg=bg_color, padx=15, pady=15)
        
        # Bindings to close
        self.root.bind("<FocusOut>", lambda e: self.hide())
        self.root.bind("<Escape>", lambda e: self.hide())
        # To close on click inside
        self.root.bind("<Button-1>", lambda e: self.hide())
        
        # Word Label
        lbl_word = tk.Label(self.root, text=word, font=font_title, bg=bg_color, fg=title_color, justify="left")
        lbl_word.pack(anchor="w", pady=(0, 5))
        
        # Definition Label
        lbl_def = tk.Label(
            self.root, 
            text=definition, 
            font=font_body, 
            bg=bg_color, 
            fg=fg_color, 
            justify="left", 
            wraplength=350
        )
        lbl_def.pack(anchor="w")
        
        self.root.update_idletasks()
        
        # Adjust position if it goes off screen
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        
        final_x = min(x + 10, screen_width - width - 10)
        final_y = min(y + 10, screen_height - height - 10)
        
        self.root.geometry(f"+{final_x}+{final_y}")
        
        # Focus so we can catch FocusOut and Escape
        self.root.focus_force()
        self.root.mainloop()
        
    def hide(self) -> None:
        if self.root:
            self.root.destroy()
            self.root = None
