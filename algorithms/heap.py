"""
heap.py - binary min-heap priority queue, written from scratch.

Items are tuples compared on their first elements, e.g. (cost, tie_breaker, node).
push and pop are O(log n) because the tree has height floor(log2 n).
"""


class MinHeap:
    __slots__ = ("items",)

    def __init__(self):
        self.items = []

    def __len__(self):
        return len(self.items)

    def push(self, item) -> None:
        """Append at the bottom, then sift up while smaller than the parent."""
        items = self.items
        items.append(item)
        i = len(items) - 1
        while i > 0:
            parent = (i - 1) >> 1
            if items[parent] <= item:
                break
            items[i] = items[parent]
            i = parent
        items[i] = item

    def pop(self):
        """Remove the root, move the last item there, then sift it down."""
        items = self.items
        last = items.pop()
        if not items:
            return last
        root = items[0]
        size, i = len(items), 0
        while True:
            child = 2 * i + 1
            if child >= size:
                break
            if child + 1 < size and items[child + 1] < items[child]:
                child += 1
            if last <= items[child]:
                break
            items[i] = items[child]
            i = child
        items[i] = last
        return root
