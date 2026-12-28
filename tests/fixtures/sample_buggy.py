"""Fixture Python module containing intentional static quality issues."""
import os


def process_items(items, buffer=[]):
    try:
        for item in items:
            for other in items:
                if item == None:
                    return eval(str(other))
        return buffer
    except:
        return None
