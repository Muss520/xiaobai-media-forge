"""Review a pet drop without rescanning files or changing the pending batch."""
from PySide6.QtCore import Qt, QAbstractListModel, QModelIndex, QSortFilterProxyModel, QSize, Signal, QEvent, QRect
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QStyledItemDelegate, QStyle, QWidget, QVBoxLayout, QHBoxLayout, QListView, QLineEdit,
                               QPushButton, QLabel, QAbstractItemView)
from .models import human_size
from .results import KIND_LABEL
from .workflow import job_kind


class FeedModel(QAbstractListModel):
    changed = Signal()

    def __init__(self, jobs, parent):
        super().__init__(parent)
        self.jobs = tuple(jobs)
        self.checked = set(range(len(jobs)))
        self.lookup = [str(j.path) + " " + KIND_LABEL[job_kind(j)] for j in jobs]

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.jobs)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = index.row()
        job = self.jobs[row]
        if role == Qt.DisplayRole:
            return job.path.name
        if role == Qt.UserRole + 1:
            label = KIND_LABEL[job_kind(job)]
            size = human_size(job.info.size) if job.info else '未读取'
            return f'{label}  ·  {size}'
        if role == Qt.UserRole + 2:
            return str(job.path.parent) if str(job.path.parent) != '.' else ''
        if role == Qt.ToolTipRole:
            return str(job.path)
        if role == Qt.UserRole:
            return self.lookup[row]
        if role == Qt.CheckStateRole:
            return Qt.Checked if row in self.checked else Qt.Unchecked
        return None

    def flags(self, index):
        return super().flags(index) | Qt.ItemIsUserCheckable

    def setData(self, index, value, role=Qt.EditRole):
        if role != Qt.CheckStateRole or not index.isValid():
            return False
        if value in (Qt.Checked, Qt.Checked.value):
            self.checked.add(index.row())
        else:
            self.checked.discard(index.row())
        self.dataChanged.emit(index, index, [role])
        self.changed.emit()
        return True

    def reset_checked(self, rows):
        self.checked = set(rows)
        if self.jobs:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.jobs)-1, 0), [Qt.CheckStateRole])
        self.changed.emit()


class FeedRow(QStyledItemDelegate):
    """Separate the filename, fixed metadata and elided folder name at every scale."""

    def sizeHint(self, option, index):
        return QSize(1, max(56, 2 * option.fontMetrics.height() + 14))

    def paint(self, p, option, index):
        p.save()
        r = option.rect
        p.setClipRect(r)
        p.setRenderHint(QPainter.Antialiasing)
        active = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        p.fillRect(r, QColor('#ececec' if active else '#f6f6f6' if hover else 'white'))
        p.setPen(QColor('#ededed'))
        p.drawLine(r.left()+8, r.bottom(), r.right()-8, r.bottom())
        checked = index.data(Qt.CheckStateRole) == Qt.Checked
        x, y = r.left()+9, r.center().y()-8
        p.setBrush(QColor('#282828' if checked else '#fff'))
        p.setPen(QPen(QColor('#282828' if checked else '#888'), 1))
        p.drawRoundedRect(x, y, 17, 17, 4, 4)
        if checked:
            p.setPen(QPen(QColor('white'), 1.9, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(x+4, y+8, x+7, y+11)
            p.drawLine(x+7, y+11, x+13, y+5)
        start, width = x+29, max(1, r.width()-48)
        line = option.fontMetrics.height()
        p.setFont(option.font)
        p.setPen(QColor('#202020'))
        p.drawText(QRect(start, y+7-line, width, line), Qt.AlignVCenter,
                   option.fontMetrics.elidedText(index.data(), Qt.ElideMiddle, width))
        small = QFont(option.font)
        small.setPixelSize(max(12, round(line*.60)))
        p.setFont(small)
        p.setPen(QColor('#595959'))
        detail = index.data(Qt.UserRole + 1)
        folder = index.data(Qt.UserRole + 2)
        suffix = width - p.fontMetrics().horizontalAdvance(detail + '    ')
        if folder and suffix > 50:
            detail += '    ' + p.fontMetrics().elidedText(folder, Qt.ElideLeft, suffix)
        p.drawText(QRect(start, y+9, width, line), Qt.AlignVCenter, detail)
        p.restore()

    def editorEvent(self, event, model, option, index):
        click = (event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton
                 and option.rect.contains(event.position().toPoint()))
        space = event.type() == QEvent.KeyPress and event.key() == Qt.Key_Space
        if click or space:
            state = Qt.Unchecked if index.data(Qt.CheckStateRole) == Qt.Checked else Qt.Checked
            return model.setData(index, state, Qt.CheckStateRole)
        return False


class FeedSelection(QWidget):
    """One draft for this visit. Back/Esc restores the previously accepted subset."""
    accepted = Signal(list)
    cancelled = Signal()

    def __init__(self, jobs):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.model = FeedModel(jobs, self)
        self.filtered = QSortFilterProxyModel(self)
        self.filtered.setSourceModel(self.model)
        self.filtered.setFilterRole(Qt.UserRole)
        self.filtered.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('搜索文件名、目录或类型')
        self.search.textChanged.connect(self.filter)
        layout.addWidget(self.search)
        self.view = QListView()
        self.view.setObjectName('feedFiles')
        self.view.setItemDelegate(FeedRow(self.view))
        self.view.setMouseTracking(True)
        self.view.setCursor(Qt.PointingHandCursor)
        self.view.setUniformItemSizes(True)
        self.view.setTextElideMode(Qt.ElideMiddle)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.view.setSelectionMode(QAbstractItemView.SingleSelection)
        self.view.setAccessibleName('选择本次交给小白的文件，按空格切换')
        self.view.setModel(self.filtered)
        self.view.setMinimumHeight(76)
        layout.addWidget(self.view, 1)
        toolbar = QHBoxLayout()
        self.count = QLabel()
        self.count.setObjectName('muted')
        self.count.setWordWrap(True)
        toolbar.addWidget(self.count, 1)
        self.all = QPushButton('全选')
        self.none = QPushButton('取消全选')
        for button, select in ((self.all, True), (self.none, False)):
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False, add=select: self.select_visible(add))
            button.setToolTip('只更改当前搜索结果中的勾选状态')
            toolbar.addWidget(button)
        layout.addLayout(toolbar)
        bottom = QHBoxLayout()
        self.back = QPushButton('返回')
        self.back.setAutoDefault(False)
        self.back.clicked.connect(self.cancelled)
        self.apply = QPushButton('确认选择')
        self.apply.setObjectName('primary')
        self.apply.setAutoDefault(False)
        self.apply.clicked.connect(self.commit)
        bottom.addWidget(self.back)
        bottom.addWidget(self.apply, 1)
        layout.addLayout(bottom)
        self.model.changed.connect(self.refresh)

    def prepare(self, current):
        self.search.clear()
        ids = {j.id for j in current}
        self.model.reset_checked(i for i, job in enumerate(self.model.jobs) if job.id in ids)
        self.view.scrollToTop()
        self.search.setFocus()

    def select_visible(self, select):
        rows = {self.filtered.mapToSource(self.filtered.index(i, 0)).row()
                for i in range(self.filtered.rowCount())}
        current = self.model.checked
        self.model.reset_checked(current | rows if select else current - rows)

    def filter(self, text):
        self.filtered.setFilterFixedString(text.strip())
        self.refresh()

    def refresh(self):
        chosen = len(self.model.checked)
        visible = self.filtered.rowCount()
        filtering = bool(self.search.text().strip())
        self.count.setText(f'已选 {chosen} 项' + (f' · 匹配 {visible} 项' if filtering else ''))
        self.all.setEnabled(visible > 0)
        self.none.setEnabled(visible > 0)
        self.all.setText('选中匹配' if filtering else '全选')
        self.none.setText('取消匹配' if filtering else '取消全选')
        self.apply.setEnabled(chosen > 0)

    def commit(self):
        if self.model.checked:
            self.accepted.emit([j for i, j in enumerate(self.model.jobs) if i in self.model.checked])
