"""Switch the existing side grids and frequency marks during the opening."""

import pygame

# Three regions per side, from the centre panel outward, in the source photo.
_SIDE_GRIDS = (
    ((234, 222), (294, 222), (294, 783), (234, 807)),
    ((170, 468), (234, 468), (234, 807), (170, 824)),
    ((36, 657), (170, 628), (170, 824), (36, 857)),
    ((1519, 226), (1578, 226), (1578, 805), (1519, 783)),
    ((1578, 468), (1638, 468), (1638, 823), (1578, 805)),
    ((1638, 627), (1763, 660), (1763, 859), (1638, 823)),
)

# The green inter-label runs have different lengths; the digits stay readable.
_TICK_RUNS = (
    (382, 465),
    (524, 607),
    (669, 746),
    (812, 891),
    (935, 1031),
    (1074, 1170),
    (1216, 1315),
    (1360, 1425),
)


class OpeningTrim:
    """Darken selected sections while keeping the existing marks and text shapes."""

    def __init__(self):
        self.walls = tuple(self._shade(points) for points in _SIDE_GRIDS)
        self.lower_row = self._shade(((342, 774), (1474, 774), (1474, 803), (342, 803)))
        self.marks = tuple(
            self._shade(((left, 804), (right, 804), (right, 844), (left, 844)))
            for left, right in _TICK_RUNS
        )

    @staticmethod
    def _shade(points):
        """Make a small translucent mask in source coordinates for one section."""
        xs, ys = zip(*points)
        left, top = min(xs), min(ys)
        surface = pygame.Surface((max(xs) - left, max(ys) - top), pygame.SRCALPHA)
        pygame.draw.polygon(surface, (0, 0, 0, 234), [(x - left, y - top) for x, y in points])
        return surface, (left, top)

    def draw(self, image, lights):
        """Apply the masks before the whole display is faded by the renderer."""
        image.blit(*self.lower_row)
        if lights.walls != 4:
            for index, (shade, position) in enumerate(self.walls):
                band = index % 3
                if lights.walls == 1 and band == 0:
                    continue
                area = shade.get_rect()
                if lights.walls == 3 or (lights.walls == 2 and band < 2):
                    cutoff = 662 if lights.walls == 3 else 503
                    area.height = max(0, min(area.height, cutoff - position[1]))
                image.blit(shade, position, area)
        for index, shade in enumerate(self.marks):
            if not lights.marks & (1 << index):
                image.blit(*shade)
