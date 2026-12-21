"""Entry point of the bundled engine."""
import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()  # worker processes start through this same file
    from drum2midi.sidecar import main
    main()
