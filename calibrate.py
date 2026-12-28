# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
import tkinter as tk
from tkinter import messagebox, simpledialog

from PIL import Image, ImageTk

from tracker import profile_from_frame, Tracker


class Calibration(tk.Toplevel):
    instructions = [
        'Drag over the entire horizontal track, from end to end. Exclude the progress line.',
        'Drag tightly around the moving control bar, including both ends.',
        'Drag tightly around the fish marker. For a plain line, stay inside its edges.',
    ]

    def __init__(self, root, frame, save):
        super().__init__(root)
        self.title('Rod calibration')
        self.configure(bg='#103950')
        self.minsize(700, 420)
        self.frame = frame
        self.save = save
        self.boxes = []
        self.start = None   # Where a box or a move began, on the picture.
        self.fitted = True   # Until the first zoom, the picture fills the window.
        self.origin, self.scale = (0,0), 1
        self.tip = tk.Label(self, fg='white', bg='#103950', font=('Segoe UI', 11, 'bold'))
        self.tip.pack(padx=16, pady=14)
        buttons = tk.Frame(self, bg='#103950')
        buttons.pack(side='bottom', pady=12)
        for text, command in [('Undo last box', self.undo), ('Zoom in', lambda: self.zoom(1.5)),
                              ('Zoom out', lambda: self.zoom(1/1.5)), ('Fit', self.fit)]:
            tk.Button(buttons, text=text, command=command, padx=10).pack(side='left', padx=4)
        tk.Label(buttons, fg='#b5d7e1', bg='#103950', font=('Segoe UI', 10),
                 text='Scroll to zoom. Hold the right mouse button to move the picture.').pack(side='left', padx=12)
        self.canvas = tk.Canvas(self, cursor='crosshair', highlightthickness=0, bg='#082435')
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Button-1>', self.press)
        self.canvas.bind('<B1-Motion>', self.drag)
        self.canvas.bind('<ButtonRelease-1>', self.release)
        self.canvas.bind('<Button-3>', self.grip)
        self.canvas.bind('<B3-Motion>', self.move)
        self.canvas.bind('<Configure>', lambda _: self.fit() if self.fitted else self.draw())
        self.bind('<MouseWheel>', self.wheel)
        self.bind('<Escape>', lambda _: self.destroy())
        self.geometry(f'1100x700+{root.winfo_x()}+{max(0,root.winfo_y())}')
        self.state('zoomed')
        self.grab_set()
        self.lift()
        self.focus_force()

    def fit(self):
        """Show the whole picture, or the track once it is selected."""
        h, w = self.frame.shape[:2]
        x, y, r, b = 0, 0, w, h
        if self.boxes:
            x, y, r, b = self.boxes[0]
            pad = max(22, b-y)
            x, y, r, b = max(0,x-pad), max(0,y-pad), min(w,r+pad), min(h,b+pad)
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.scale = min(width/(r-x), height/(b-y))
        self.origin = (x+r-width/self.scale)/2, (y+b-height/self.scale)/2
        self.fitted = True
        self.draw()

    def zoom(self, factor, at=None):
        """Zoom in or out around a point of the canvas, by default its middle."""
        h, w = self.frame.shape[:2]
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        u, v = at or (width/2, height/2)
        x, y = self.picture(u, v)
        self.scale = max(min(width/w, height/h), min(32, self.scale*factor))
        self.origin = x-u/self.scale, y-v/self.scale
        self.fitted = False
        self.draw()

    def wheel(self, event):
        self.zoom(1.25 if event.delta>0 else 1/1.25, (event.x_root-self.canvas.winfo_rootx(),
                                                      event.y_root-self.canvas.winfo_rooty()))

    def grip(self, event):
        self.held = self.picture(event.x, event.y)

    def move(self, event):
        self.origin = self.held[0]-event.x/self.scale, self.held[1]-event.y/self.scale
        self.fitted = False
        self.draw()

    def picture(self, u, v):
        """The place on the picture under a point of the canvas."""
        return self.origin[0]+u/self.scale, self.origin[1]+v/self.scale

    def draw(self):
        h, w = self.frame.shape[:2]
        step = min(len(self.boxes), 2)
        self.tip.config(text=f'{step+1} of 3     {self.instructions[step]}')
        # Part of the picture always stays in view.
        spans = self.canvas.winfo_width()/self.scale, self.canvas.winfo_height()/self.scale
        self.origin = tuple(max(-.8*span, min(size-.2*span, place))
                            for place, size, span in zip(self.origin, (w,h), spans))
        # Enlarge only what shows, or a high zoom would take too long.
        x, y = (max(0, int(place)) for place in self.origin)
        r, b = (min(size, int(place+span)+1) for place, size, span in zip(self.origin, (w,h), spans))
        self.canvas.delete('all')
        if r>x and b>y:
            size = max(1,round((r-x)*self.scale)), max(1,round((b-y)*self.scale))
            part = Image.fromarray(self.frame[y:b,x:r,::-1])
            self.photo = ImageTk.PhotoImage(part.resize(size, Image.Resampling.NEAREST))
            self.canvas.create_image(*self.on_canvas(x, y), image=self.photo, anchor='nw')
        for box, color in zip(self.boxes, ['#ffcd65','#49ffdf']):
            self.canvas.create_rectangle(*self.on_canvas(*box[:2]), *self.on_canvas(*box[2:]), outline=color)

    def on_canvas(self, x, y):
        return (x-self.origin[0])*self.scale, (y-self.origin[1])*self.scale

    def undo(self):
        if self.boxes:
            self.boxes.pop()
            self.fit()

    def press(self, event):
        self.start = self.picture(event.x, event.y)

    def drag(self, event):
        if self.start:
            self.canvas.delete('selection')
            self.canvas.create_rectangle(*self.on_canvas(*self.start), event.x, event.y, outline='#ff934f',
                                         width=2, tags='selection')

    def release(self, event):
        if not self.start:
            return
        (a, b), (c, d) = self.start, self.picture(event.x, event.y)
        self.start = None
        left, right = sorted(map(round, (a,c)))
        top, bottom = sorted(map(round, (b,d)))
        h, w = self.frame.shape[:2]
        box = (max(0,left), max(0,top), min(w,right), min(h,bottom))
        if box[2]-box[0] < [100,10,2][len(self.boxes)] or box[3]-box[1] < 4:
            messagebox.showinfo('Box too small', 'Draw a larger box.', parent=self)
            self.draw()
            return
        self.boxes.append(box)
        if len(self.boxes) < 3:
            self.fit()
            return
        try:
            data = profile_from_frame(self.frame, *self.boxes)
            tracker = Tracker((w,h), data)
            x, y, r, b = tracker.roi
            if tracker.locate(self.frame[y:b,x:r]) is None:
                raise ValueError('Could not lock onto these selections.')
        except ValueError as error:
            messagebox.showerror('Try again', str(error), parent=self)
            self.boxes.clear()
            self.fit()
            return
        name = simpledialog.askstring('Save profile', 'Rod or skin name', parent=self)
        if name and name.strip() and self.save(name.strip(), data, self):
            self.destroy()
        else:
            self.undo()
