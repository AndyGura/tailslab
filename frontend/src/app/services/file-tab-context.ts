import { Injectable } from '@angular/core';
import { BehaviorSubject } from 'rxjs';

/**
 * Of the tab an editor is in (`FileTabComponent` provides one per tab): every open file's editor stays alive while
 * another tab shows, hidden. A 3D editor pauses its world while its tab is hidden (`active$`), keeping its camera and
 * selection for the user's return
 */
@Injectable()
export class FileTabContext {
  readonly active$ = new BehaviorSubject<boolean>(true);
}
