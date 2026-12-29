"""Keep action text readable when the professional workspace gets narrow."""
from PySide6.QtWidgets import QWidget,QGridLayout,QSizePolicy,QLayout
from PySide6.QtCore import QEvent,QTimer

class ActionToolbar(QWidget):
    def __init__(self,buttons):
        super().__init__();self.buttons=buttons;self.columns=0
        self.grid=QGridLayout(self);self.grid.setContentsMargins(0,0,0,0);self.grid.setSpacing(8)
        self.grid.setSizeConstraint(QLayout.SetNoConstraint)
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.labels = [button.text() for button in buttons]
        self.short = ['添加', '移除', '清空', '重试']
        for button, label in zip(buttons,self.labels):
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.setProperty('toolbar', True)
        self.reflow()

    def reflow(self):
        # Prefer a single row of short, descriptive actions over a second
        # row that would push the first file below the viewport.
        gap = self.grid.spacing()
        def extent(labels):
            return sum(b.fontMetrics().horizontalAdvance(label)+22 for b,label in zip(self.buttons,labels)) + gap*(len(labels)-1)
        short = extent(self.labels) > self.width()
        labels = self.short if short else self.labels
        for button, text in zip(self.buttons, labels):
            if button.text()!=text:
                button.setText(text)
        columns = 4 if self.width() >= extent(labels) else 2
        height = max(button.sizeHint().height() for button in self.buttons)
        self.setFixedHeight(height if columns==4 else 2*height + self.grid.spacing())
        if columns==self.columns:return
        self.columns=columns
        for button in self.buttons:self.grid.removeWidget(button)
        for i,button in enumerate(self.buttons):self.grid.addWidget(button,i//columns,i%columns)
        for i in range(4):self.grid.setColumnStretch(i,1 if i<columns else 0)
    def resizeEvent(self,event):super().resizeEvent(event);self.reflow()
    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange,QEvent.StyleChange):QTimer.singleShot(0,self.reflow)
