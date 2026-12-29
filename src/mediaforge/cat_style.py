"""Optional pixel accessories for Xiaobai, on a separate layer above the original poses."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap,QColor,QPainter,QRegion

STYLES={'classic':'原版小白','bow':'小蝴蝶结','beret':'小画家','sprout':'发芽啦'}

# Between the ears, in the 32 px local coordinate system. The paw anchor below
# the character is independent of these mounts, even during a jump or a nap.
MOUNTS=(
    (15,7),(15,7),(15,7),(15,7),(15,7),(15,7),(15,9),(15,9),(15,9),(15,7),
    (15,7),(15,7),(16,8),(16,8),(15,9),(16,9),(16,9),(16,9),(12,14),(14,8),
    (15,8),(15,10),(14,9),(15,8),(14,14),(14,13),(15,15),(14,14),(15,7),(15,10),
    (15,10),(15,10),(15,9),(14,10),(16,9),(18,10),(16,9),(16,9),(16,9),(16,9),
    (15,10),(16,9),(16,9),(16,10),(14,11),(15,12),(17,10),(17,11),(14,15),(12,14),
    (13,14),(15,10),(16,8),(16,9),(16,11),(16,8),(16,9),(16,9),(16,9),(16,10),
    (13,15),(14,18),(13,18),(13,18),(16,10),(16,10),(18,10),(16,10),(19,11),(19,11),
    (19,11),(16,11),(16,9),(16,10),(16,11),(16,10),(14,14),(16,7),(14,11),(15,10),
    (16,13),(15,12),(16,13),(15,12),(18,12),(17,12),(15,15),(15,13),(14,13),(15,11),
    (15,11),(15,11)
)

# Dots are transparent. Only integer coordinates are used, including preview icons.
PATCHES={
    'bow':(5,-4,(
        '###...###',
        '#w#.#.#w#',
        '#g#####g#',
        '###gwg###',
        '#g#####g#',
        '###...###')),
    'beret':(-1,-6,(
        '........##....',
        '....########..',
        '..##gggggggg#.',
        '.##gwwggggggg#',
        '##ggggggggggg#',
        '#gggggggggg##.',
        '.##########...')),
    'sprout':(0,-6,(
        '.....###',
        '###.#gw#',
        '#wg####.',
        '.####...',
        '...#....',
        '...#....',
        '...#....'))
}
COLORS={'#':QColor('#121212'),'w':QColor('#ffffff'),'g':QColor('#737373')}


def pose(base, frame, style):
    if style not in PATCHES or frame>=len(MOUNTS):
        return base
    x,y=MOUNTS[frame]
    dx,dy,grid=PATCHES[style]
    x=x+dx-len(grid[0])//2
    # Sleeping and side-facing poses have lower crowns than their ears.
    correction={'bow':{84:1},'beret':{50:2,84:1},
                'sprout':{28:2,39:1,49:1,50:3,51:1,52:2,55:1,68:1,71:1,84:3,86:2,88:1,90:1,91:1}}
    y=y+dy+correction[style].get(frame,0)
    result=QPixmap(base)
    p=QPainter(result)
    for row,pattern in enumerate(grid):
        for col,cell in enumerate(pattern):
            if cell in COLORS:
                p.fillRect(x+col,y+row,1,1,COLORS[cell])
    p.end()
    return result


def outline(p,pixels,x,y):
    """One logical pixel of light edging for dark desktops."""
    silhouette=QRegion(pixels.mask())
    margin=QRegion()
    for a,b in ((1,0),(-1,0),(0,1),(0,-1)):
        margin|=silhouette.translated(x+a,y+b)
    p.save()
    p.setClipRegion(margin)
    p.fillRect(x-1,y-1,pixels.width()+2,pixels.height()+2,QColor('white'))
    p.restore()


def style_icon(pet,name):
    from PySide6.QtGui import QIcon
    frame=pose(pet.raw_frames[0],0,name)
    result=QIcon()
    for side in (32,64,96,128,160):
        result.addPixmap(frame.scaled(side,side,Qt.KeepAspectRatio,Qt.FastTransformation))
    return result
