""" This is the main file of the project. It is used to run the project. """

import getopt
import sys
import FabOMatic
import logging


def getArgLoglevel():
    try:
        options, _ = getopt.getopt(sys.argv[1:], "l:", ["loglevel="])
        for name, value in options:
            if name in ["-l", "--loglevel"]:
                return int(value)
    except (getopt.GetoptError, ValueError) as e:
        print(f"Invalid arguments ({e}), usage: run.py [-l LEVEL | --loglevel LEVEL]")
    return logging.INFO


try:
    FabOMatic.start(getArgLoglevel())
except (KeyboardInterrupt, SystemExit):
    logging.info("Exiting...")
    sys.exit()
