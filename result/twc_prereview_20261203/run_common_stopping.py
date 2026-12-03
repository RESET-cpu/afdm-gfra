"""Final author-approved stopping: no extra floor, common tolerance 5e-4."""
import sys
sys.dont_write_bytecode = True
import run_normal_stopping as normal

normal.run.ST['ep']['convergence_tolerance'] = 5e-4

if __name__ == '__main__':
    normal.run.main()
