import { Injectable } from '@angular/core';
import { BehaviorSubject } from 'rxjs';

const STORAGE_KEY_MUST_LINK = 'cortado_mustLink';
const STORAGE_KEY_CANNOT_LINK = 'cortado_cannotLink';

function loadFromStorage(key: string): [number, number][] {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

class UnionFind {
  private parent = new Map<number, number>();

  find(x: number): number {
    if (!this.parent.has(x)) this.parent.set(x, x);
    if (this.parent.get(x) !== x) {
      this.parent.set(x, this.find(this.parent.get(x)!));
    }
    return this.parent.get(x)!;
  }

  union(x: number, y: number): void {
    this.parent.set(this.find(x), this.find(y));
  }

  connected(x: number, y: number): boolean {
    return this.find(x) === this.find(y);
  }
}

@Injectable({ providedIn: 'root' })
export class ConstraintService {
  private _mustLink = new BehaviorSubject<[number, number][]>(loadFromStorage(STORAGE_KEY_MUST_LINK));
  private _cannotLink = new BehaviorSubject<[number, number][]>(loadFromStorage(STORAGE_KEY_CANNOT_LINK));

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

  private buildUnionFind(mustLinks: [number, number][]): UnionFind {
    const uf = new UnionFind();
    for (const [a, b] of mustLinks) {
      uf.union(a, b);
    }
    return uf;
  }

  /** Returns an error message string if the constraint cannot be added, otherwise null. */
  addMustLink(bid1: number, bid2: number): string | null {
    if (this.pairExists(this._cannotLink.value, bid1, bid2)) {
      return 'This pair already has a cannot-link constraint.';
    }
    if (this.pairExists(this._mustLink.value, bid1, bid2)) {
      return 'This must-link constraint already exists.';
    }
    const uf = this.buildUnionFind([...this._mustLink.value, [bid1, bid2]]);
    for (const [a, b] of this._cannotLink.value) {
      if (uf.connected(a, b)) {
        return `Transitive conflict: adding this must-link would put #${a + 1} and #${b + 1} (cannot-link) into the same group.`;
      }
    }
    const updated = [...this._mustLink.value, [bid1, bid2] as [number, number]];
    this._mustLink.next(updated);
    localStorage.setItem(STORAGE_KEY_MUST_LINK, JSON.stringify(updated));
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
    const uf = this.buildUnionFind(this._mustLink.value);
    if (uf.connected(bid1, bid2)) {
      return `Transitive conflict: #${bid1 + 1} and #${bid2 + 1} are already in the same must-link group.`;
    }
    const updated = [...this._cannotLink.value, [bid1, bid2] as [number, number]];
    this._cannotLink.next(updated);
    localStorage.setItem(STORAGE_KEY_CANNOT_LINK, JSON.stringify(updated));
    return null;
  }

  removeMustLink(bid1: number, bid2: number): void {
    const updated = this._mustLink.value.filter(
      ([a, b]) => !((a === bid1 && b === bid2) || (a === bid2 && b === bid1))
    );
    this._mustLink.next(updated);
    localStorage.setItem(STORAGE_KEY_MUST_LINK, JSON.stringify(updated));
  }

  removeCannotLink(bid1: number, bid2: number): void {
    const updated = this._cannotLink.value.filter(
      ([a, b]) => !((a === bid1 && b === bid2) || (a === bid2 && b === bid1))
    );
    this._cannotLink.next(updated);
    localStorage.setItem(STORAGE_KEY_CANNOT_LINK, JSON.stringify(updated));
  }

  clearAll(): void {
    this._mustLink.next([]);
    this._cannotLink.next([]);
    localStorage.removeItem(STORAGE_KEY_MUST_LINK);
    localStorage.removeItem(STORAGE_KEY_CANNOT_LINK);
  }
}
