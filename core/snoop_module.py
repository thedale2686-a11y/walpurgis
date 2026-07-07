import os
from pathlib import Path
import logging
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

logger = logging.getLogger("AntigravityAgent.Snoop")

class SnoopModule:
    def __init__(self, monitored_paths, dispatch_callback):
        self.monitored_paths = [Path(p).resolve() for p in monitored_paths]
        self.dispatch_callback = dispatch_callback
        self.observer = None
        self.handler = SnoopHandler(self.monitored_paths, self.dispatch_callback)

    def start(self):
        logger.info("SnoopModule: Running initial scan.")
        self.initial_scan()
        
        logger.info("SnoopModule: Starting filesystem observer.")
        self.observer = Observer()
        watched_dirs = set()
        for path in self.monitored_paths:
            # Determine directory to watch
            if path.exists():
                if path.is_dir():
                    watched_dirs.add(path)
                else:
                    watched_dirs.add(path.parent)
            else:
                watched_dirs.add(path.parent)
                
        for d in watched_dirs:
            if d.exists():
                self.observer.schedule(self.handler, path=str(d), recursive=True)
                logger.info(f"SnoopModule: Watching directory {d}")
                
        self.observer.start()

    def stop(self):
        if self.observer:
            self.observer.stop()
            self.observer.join()
            logger.info("SnoopModule: Filesystem observer stopped.")

    def initial_scan(self):
        for path in self.monitored_paths:
            if path.exists():
                if path.is_dir():
                    try:
                        for root, dirs, files in os.walk(path):
                            for f in files:
                                file_path = Path(root) / f
                                self.dispatch_callback(str(file_path))
                    except Exception as e:
                        logger.error(f"Error scanning directory {path}: {e}")
                else:
                    self.dispatch_callback(str(path))

class SnoopHandler(FileSystemEventHandler):
    def __init__(self, monitored_paths, dispatch_callback):
        self.monitored_paths = monitored_paths
        self.dispatch_callback = dispatch_callback

    def is_monitored(self, path):
        try:
            path_resolved = Path(path).resolve()
        except Exception:
            path_resolved = Path(path).absolute()
            
        for mp in self.monitored_paths:
            try:
                mp_resolved = mp.resolve()
            except Exception:
                mp_resolved = mp.absolute()
                
            if mp_resolved == path_resolved:
                return True
            if mp_resolved.is_dir() and path_resolved.is_relative_to(mp_resolved):
                return True
        return False

    def on_any_event(self, event):
        if event.is_directory:
            return
        if event.event_type not in ('modified', 'created', 'deleted', 'moved'):
            return
        
        src_path = event.src_path
        if self.is_monitored(src_path):
            logger.info(f"SnoopModule: Event detected on {src_path} (type: {event.event_type})")
            self.dispatch_callback(src_path)
            
        if hasattr(event, 'dest_path') and event.dest_path:
            if self.is_monitored(event.dest_path):
                logger.info(f"SnoopModule: Moved destination detected on {event.dest_path}")
                self.dispatch_callback(event.dest_path)
