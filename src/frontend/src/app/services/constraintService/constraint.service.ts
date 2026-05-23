import { Injectable } from '@angular/core';
import { BehaviorSubject } from 'rxjs';

@Injectable({ providedIn: 'root' })
export class ConstraintService {
  private _mustLink = new BehaviorSubject<[number, number][]>([]);
  private _cannotLink = new BehaviorSubject<[number, number][]>([]);

  mustLink$ = this._mustLink.asObservable();
  cannotLink$ = this._cannotLink.asObservable();

  get mustLink(): [number, number][] {
    return this._mustLink.value;
  }

  get cannotLink(): [number, number][] {
    return this._cannotLink.value;
  }

  private pairExists(list: [number, number][], bid1: number, bid2: number): boolean {
    return list.some(([a, b]) => (a === bid1 && b === bid2) || (a === bid2 && b === bid1));
  }

  /** Returns an error message string if the constraint cannot be added, otherwise null. */
  addMustLink(bid1: number, bid2: number): string | null {
    if (this.pairExists(this._cannotLink.value, bid1, bid2)) {
      return 'This pair already has a cannot-link constraint.';
    }
    if (this.pairExists(this._mustLink.value, bid1, bid2)) {
      return 'This must-link constraint already exists.';
    }
    this._mustLink.next([...this._mustLink.value, [bid1, bid2]]);
    return null;
  }

  /** Returns an error message string if the constraint cannot be added, otherwise null. */
  addCannotLink(bid1: number, bid2: number): string | null {
    if (this.pairExists(this._mustLink.value, bid1, bid2)) {
      return 'This pair already has a must-link constraint.';
    }
    if (this.pairExists(this._cannotLink.value, bid1, bid2)) {
      return 'This cannot-link constraint already exists.';
    }
    this._cannotLink.next([...this._cannotLink.value, [bid1, bid2]]);
    return null;
  }

  removeMustLink(bid1: number, bid2: number): void {
    this._mustLink.next(
      this._mustLink.value.filter(
        ([a, b]) => !((a === bid1 && b === bid2) || (a === bid2 && b === bid1))
      )
    );
  }

  removeCannotLink(bid1: number, bid2: number): void {
    this._cannotLink.next(
      this._cannotLink.value.filter(
        ([a, b]) => !((a === bid1 && b === bid2) || (a === bid2 && b === bid1))
      )
    );
  }

  clearAll(): void {
    this._mustLink.next([]);
    this._cannotLink.next([]);
  }
}


    );
  }

  removeCannotLink(bid1: number, bid2: number): void {
    this._cannotLink.next(
      this._cannotLink.value.filter(
        ([a, b]) => !((a === bid1 && b === bid2) || (a === bid2 && b === bid1))
      )
    );
  }

  clearAll(): void {
    this._mustLink.next([]);
    this._cannotLink.next([]);
  }
}
