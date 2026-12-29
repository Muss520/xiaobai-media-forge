"""One batch's outputs. Nothing is opened or exported from unrelated history."""
import csv
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QLabel,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)
from .models import human_size
from .workflow import job_kind

KIND_LABEL = {'video': '视频', 'image': '图片', 'live': 'Live Photo'}
TERMINAL = {'完成', '失败', '已取消'}


def result_folders(jobs):
    return list(dict.fromkeys(j.output if j.output.is_dir() else j.output.parent
                              for j in jobs if j.status == '完成' and j.output))


def open_path(parent, path):
    if not path or not path.exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
        QMessageBox.warning(parent, '无法打开', f'请检查文件是否已移动，或磁盘是否仍在连接。\n{path}')


def open_results(parent, jobs, automatic=False):
    folders = result_folders(jobs)
    if not folders:
        return
    if len(folders) == 1:
        if not automatic or folders[0].is_dir():
            open_path(parent, folders[0])
        return
    # A folder batch can span hundreds of directories. Let the user pick one.
    card = QDialog(parent, Qt.Window | Qt.WindowMaximizeButtonHint | Qt.WindowCloseButtonHint)
    card.setAttribute(Qt.WA_DeleteOnClose)
    card.setWindowTitle('选择结果文件夹')
    layout = QVBoxLayout(card)
    layout.addWidget(QLabel(f'结果已保存到 {len(folders)} 个文件夹 · 双击路径打开'))
    listing = QListWidget()
    listing.setTextElideMode(Qt.ElideMiddle)
    for folder in folders:
        row = QListWidgetItem(str(folder))
        row.setToolTip(str(folder))
        listing.addItem(row)
    listing.setCurrentRow(0)
    listing.itemDoubleClicked.connect(lambda row: open_path(card, folders[listing.row(row)]))
    layout.addWidget(listing)
    buttons = QDialogButtonBox()
    buttons.addButton('关闭', QDialogButtonBox.RejectRole).clicked.connect(card.close)
    choose = buttons.addButton('打开选中目录', QDialogButtonBox.ActionRole)
    choose.setObjectName('primary')
    choose.clicked.connect(lambda: open_path(card, folders[listing.currentRow()]))
    layout.addWidget(buttons)
    card.resize(min(760, card.screen().availableGeometry().width() - 48), 380)
    card.show()


def size_summary(jobs):
    source = result = 0
    for job in jobs:
        if job.status == '完成' and job.info:
            source += job.info.size
            result += job.output_size
    if not source:
        return ''
    difference = '节省' if source > result else '增加' if source < result else '体积不变'
    extra = ' ' + human_size(abs(source - result)) if source != result else ''
    return f'{human_size(source)} → {human_size(result)}   ·   {difference}{extra}'


def _cell(value):
    """CSV may be opened by Excel. File names and tool errors are untrusted text."""
    text = str(value)
    if text.lstrip(' \r\n\t\ufeff').startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r', '\n')):
        return "'" + text
    return text


def save_report(jobs, path):
    # Exclusive create protects an original or a previous report, even across races.
    with Path(path).open('x', encoding='utf-8-sig', newline='') as target:
        writer = csv.writer(target)
        writer.writerow(['文件名','类型','状态','原始字节','输出字节','原始分辨率','来源','输出路径','原因'])
        for job in jobs:
            info = job.info
            writer.writerow(map(_cell, [
                job.path.name, KIND_LABEL[job_kind(job)], job.status,
                info.size if info else '', job.output_size if job.status == '完成' else '',
                f'{info.width} × {info.height}' if info else '',
                ' | '.join(map(str, job.inputs or (job.path,))), job.output or '', job.error
            ]))


def choose_report(parent, jobs):
    from .paths import output_home
    default = output_home() / datetime.now().strftime('转换清单_%Y%m%d_%H%M%S.csv')
    filename, _ = QFileDialog.getSaveFileName(parent, '另存本批清单', str(default), 'CSV 清单 (*.csv)')
    if not filename:
        return
    path = Path(filename)
    if path.suffix.lower() != '.csv':
        path = path.with_name(path.name + '.csv')
    try:
        save_report(jobs, path)
    except FileExistsError:
        QMessageBox.information(parent, '清单重名', '该文件已存在，请换一个名字保存。')
    except OSError as error:
        QMessageBox.warning(parent, '无法保存清单', str(error))
    else:
        QMessageBox.information(parent, '清单已保存', f'已写入 {len(jobs)} 项记录。\n{path}')
